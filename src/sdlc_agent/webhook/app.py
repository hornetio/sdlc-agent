from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, Request, Response, status

from sdlc_agent.agents.code_agent import CodeAgent, CodeAgentInput, FixPrInput
from sdlc_agent.config import Settings
from sdlc_agent.github.client import GitHubClient
from sdlc_agent.llm import build_llm_client
from sdlc_agent.webhook.security import verify_github_signature
from sdlc_agent.webhook.workspace import clone_repo_with_token

app = FastAPI(title="sdlc-agent-webhook")


def _get_installation_id(payload: dict[str, Any]) -> int:
    inst = payload.get("installation") or {}
    inst_id = inst.get("id")
    if not inst_id:
        raise RuntimeError("No installation.id in payload")
    return int(inst_id)


def _get_repo_full_name(payload: dict[str, Any]) -> str:
    repo = payload.get("repository") or {}
    full = repo.get("full_name")
    if not full:
        raise RuntimeError("No repository.full_name in payload")
    return str(full)


def _is_pr_issue_comment(payload: dict[str, Any]) -> bool:
    issue = payload.get("issue") or {}
    return bool(issue.get("pull_request"))


def _get_issue_number(payload: dict[str, Any]) -> int:
    issue = payload.get("issue") or {}
    num = issue.get("number")
    if not num:
        raise RuntimeError("No issue.number in payload")
    return int(num)


def _comment_body(payload: dict[str, Any]) -> str:
    c = payload.get("comment") or {}
    return (c.get("body") or "").strip()


@contextmanager
def _chdir(path: Path) -> Iterator[None]:
    old = Path.cwd()
    try:
        os.chdir(path)
        yield
    finally:
        os.chdir(old)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhook")
async def webhook(
    request: Request,
    x_github_event: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
) -> Response:
    body = await request.body()
    if not verify_github_signature(body, x_hub_signature_256):
        return Response(status_code=status.HTTP_401_UNAUTHORIZED, content="bad signature")

    event = (x_github_event or "").strip()
    payload = json.loads(body.decode("utf-8", errors="ignore") or "{}")

    # We ignore ping here; GitHub App uses "ping" sometimes.
    if event in {"ping"}:
        return Response(status_code=200, content="pong")

    installation_id = _get_installation_id(payload)
    repo_full_name = _get_repo_full_name(payload)

    from github.GithubIntegration import GithubIntegration

    from sdlc_agent.github.app_auth import load_app_auth_settings

    s = load_app_auth_settings()
    integ = GithubIntegration(s.app_id, s.private_key_pem)
    token = integ.get_access_token(installation_id).token

    settings = Settings()
    llm = build_llm_client(settings)

    # API client (uses installation token)
    gh = GitHubClient(token=token)

    if event == "issues":
        action = (payload.get("action") or "").strip()
        if action not in {"opened", "edited"}:
            return Response(status_code=200, content="ignored")

        issue_number = int((payload.get("issue") or {}).get("number") or 0)
        if issue_number <= 0:
            return Response(status_code=400, content="bad issue number")

        ws = clone_repo_with_token(repo_full_name, token, ref="main")
        try:
            with _chdir(ws.path):
                agent = CodeAgent(gh=gh, llm=llm)
                agent.run_issue(CodeAgentInput(repo=repo_full_name, issue_number=issue_number))
        finally:
            ws.cleanup()

        return Response(status_code=200, content="ok")

    if event == "issue_comment":
        action = (payload.get("action") or "").strip()
        if action != "created":
            return Response(status_code=200, content="ignored")

        if not _is_pr_issue_comment(payload):
            return Response(status_code=200, content="not a pr comment")

        body_text = _comment_body(payload)
        if "SDLC_VERDICT: FIX" not in body_text:
            return Response(status_code=200, content="no fix verdict")

        pr_number = _get_issue_number(payload)  # PR number equals issue number in webhook payload
        ws = clone_repo_with_token(repo_full_name, token, ref="main")
        try:
            with _chdir(ws.path):
                agent = CodeAgent(gh=gh, llm=llm)
                agent.fix_pr(FixPrInput(repo=repo_full_name, pr_number=pr_number))
        finally:
            ws.cleanup()

        return Response(status_code=200, content="ok")

    return Response(status_code=200, content="ignored")
