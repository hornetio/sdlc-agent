from __future__ import annotations

import argparse
import os

from rich.console import Console

from sdlc_agent.agents import CodeAgent
from sdlc_agent.agents.code_agent import CodeAgentInput
from sdlc_agent.config import Settings
from sdlc_agent.github.client import GitHubClient
from sdlc_agent.llm import build_llm_client
from sdlc_agent.logging import setup_logging

console = Console()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentctl")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("version")
    sub.add_parser("doctor")

    p_llm = sub.add_parser("llm-ping", help="Call LLM with a tiny prompt (debug)")
    p_llm.add_argument("--prompt", default="Reply with OK")

    p_run = sub.add_parser("run-issue", help="MVP: create branch+PR from an Issue")
    p_run.add_argument("--repo", required=True, help="owner/repo")
    p_run.add_argument("--issue", required=True, type=int, help="Issue number")
    p_run.add_argument("--base", default="main", help="Base branch (default: main)")

    args = parser.parse_args(argv)

    settings = Settings()
    setup_logging(settings.log_level)

    if args.command == "version":
        from sdlc_agent import __version__

        console.print(__version__)
        return 0

    if args.command == "doctor":
        console.print("[green]OK[/green] CLI is working")
        console.print(f"LLM provider: {settings.llm_provider}")
        console.print(f"LLM base url: {settings.llm_base_url}")
        console.print(f"LLM model: {settings.llm_model}")
        return 0

    if args.command == "llm-ping":
        client = build_llm_client(settings)
        resp = client.generate(args.prompt)
        console.print(resp.text)
        return 0

    if args.command == "run-issue":
        token = os.getenv("GITHUB_TOKEN") or ""
        gh = GitHubClient(token=token)
        agent = CodeAgent(gh=gh)

        pr_url = agent.run(
            CodeAgentInput(repo=args.repo, issue_number=args.issue, base_branch=args.base)
        )
        console.print(f"[green]PR created:[/green] {pr_url}")
        return 0

    return 0
