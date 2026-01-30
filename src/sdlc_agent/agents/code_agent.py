from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.github.client import GitHubClient


@dataclass(frozen=True)
class CodeAgentInput:
    repo: str  # "owner/repo"
    issue_number: int
    base_branch: str = "main"


class CodeAgent:
    """
    MVP Code Agent:
    - reads Issue text
    - creates branch
    - writes an artifact file with Issue content (so PR is visible)
    - commits + pushes
    - opens Pull Request
    """

    def __init__(self, gh: GitHubClient) -> None:
        self._gh = gh

    def run(self, data: CodeAgentInput) -> str:
        issue = self._gh.get_issue(data.repo, data.issue_number)

        branch_name = f"agent/issue-{data.issue_number}"
        pr_title = f"Agent: implement Issue #{data.issue_number}"
        pr_body = (
            f"Auto-generated PR for Issue #{data.issue_number}\n\n"
            f"Original issue:\n\n"
            f"> {issue.title}\n\n"
            f"{issue.body or ''}\n"
        )

        # git setup
        self._run(["git", "fetch", "origin", data.base_branch])
        self._run(["git", "checkout", data.base_branch])
        self._run(["git", "pull", "--ff-only", "origin", data.base_branch])

        # create/update branch
        self._run(["git", "checkout", "-B", branch_name])

        # write artifact file (visible change)
        out_dir = Path(".sdlc_agent")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"issue_{data.issue_number}.md"
        out_path.write_text(
            f"# Issue #{data.issue_number}\n\n"
            f"## Title\n{issue.title}\n\n"
            f"## Body\n{issue.body or ''}\n",
            encoding="utf-8",
        )

        self._run(["git", "add", str(out_path)])
        # commit can be no-op if file unchanged
        self._run(
            ["git", "commit", "-m", f"chore: scaffold work for Issue #{data.issue_number}"],
            allow_fail=True,
        )

        # push (Actions uses GITHUB_TOKEN; local uses configured credentials)
        self._run(["git", "push", "-u", "origin", branch_name])

        # open PR (idempotency: if PR exists, create_pull will fail; for MVP we keep it simple)
        pr = self._gh.create_pr(
            repo_full_name=data.repo,
            title=pr_title,
            body=pr_body,
            head=branch_name,
            base=data.base_branch,
        )

        return pr.html_url

    @staticmethod
    def _run(cmd: list[str], allow_fail: bool = False) -> None:
        r = subprocess.run(cmd, check=False, text=True, capture_output=True)
        if r.returncode != 0 and not allow_fail:
            cmd_str = " ".join(cmd)
            raise RuntimeError(
                f"Command failed: {cmd_str}\n" f"STDOUT:\n{r.stdout}\n" f"STDERR:\n{r.stderr}"
            )
