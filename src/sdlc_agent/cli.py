from __future__ import annotations

import argparse
import os

from rich.console import Console

from sdlc_agent.agents import CodeAgent, ReviewerAgent
from sdlc_agent.agents.code_agent import CodeAgentInput
from sdlc_agent.agents.fix_loop import FixLoop, FixLoopInput
from sdlc_agent.agents.reviewer_agent import ReviewerInput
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

    p_rev = sub.add_parser("review-pr", help="Post AI review into PR")
    p_rev.add_argument("--repo", required=True, help="owner/repo")
    p_rev.add_argument("--pr", required=True, type=int, help="PR number")
    p_rev.add_argument("--ci", default=None, help="CI conclusion (success|failure|...)")

    p_fix = sub.add_parser("fix-loop", help="Run fix loop if reviewer requested FIX")
    p_fix.add_argument("--repo", required=True, help="owner/repo")
    p_fix.add_argument("--pr", required=True, type=int, help="PR number")
    p_fix.add_argument("--base", default="main")
    p_fix.add_argument("--max-iters", type=int, default=3)

    args = parser.parse_args(argv)

    settings = Settings()
    setup_logging(settings.log_level)

    if args.command == "version":
        from sdlc_agent import __version__

        console.print(__version__)
        return 0

    if args.command == "doctor":
        console.print("[green]OK[/green] CLI работает")
        console.print(f"LLM provider: {settings.llm_provider}")
        console.print(f"LLM base url: {settings.llm_base_url}")
        console.print(f"LLM model: {settings.llm_model}")
        return 0

    if args.command == "llm-ping":
        client = build_llm_client(settings)
        resp = client.generate(args.prompt)
        console.print(resp.text)
        return 0

    token = os.getenv("GITHUB_TOKEN") or ""
    gh = GitHubClient(token=token)

    if args.command == "run-issue":
        agent = CodeAgent(gh=gh)
        pr_url = agent.run(
            CodeAgentInput(repo=args.repo, issue_number=args.issue, base_branch=args.base)
        )
        console.print(f"[green]PR создан:[/green] {pr_url}")
        return 0

    if args.command == "review-pr":
        llm = build_llm_client(settings)
        reviewer = ReviewerAgent(gh=gh, llm=llm)
        reviewer.run(ReviewerInput(repo=args.repo, pr_number=args.pr, ci_conclusion=args.ci))
        console.print("[green]Ревью опубликовано.[/green]")
        return 0

    if args.command == "fix-loop":
        loop = FixLoop(gh=gh)
        res = loop.run(
            FixLoopInput(
                repo=args.repo,
                pr_number=args.pr,
                base_branch=args.base,
                max_iters=args.max_iters,
            )
        )
        console.print(f"[green]Fix loop result:[/green] {res}")
        return 0

    return 0
