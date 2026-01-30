from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.agents.code_agent import CodeAgent
from sdlc_agent.github.client import GitHubClient


@dataclass(frozen=True)
class FixLoopInput:
    repo: str
    pr_number: int
    base_branch: str = "main"
    max_iters: int = 3


_VERDICT_RE = re.compile(r"SDLC_VERDICT:\s*(APPROVE|FIX)\b", re.IGNORECASE)
_ITER_RE = re.compile(r"^sdlc-iter-(\d+)$", re.IGNORECASE)


def _extract_verdict(comments: list[str]) -> str | None:
    for body in reversed(comments):
        m = _VERDICT_RE.search(body or "")
        if m:
            return m.group(1).upper()
    return None


def _current_iter(labels: list[str]) -> int:
    it = 0
    for lbl in labels:
        m = _ITER_RE.match(lbl)
        if m:
            it = max(it, int(m.group(1)))
    return it


class FixLoop:
    def __init__(self, gh: GitHubClient) -> None:
        self._gh = gh

    def run(self, data: FixLoopInput) -> str:
        labels = self._gh.get_pr_labels(data.repo, data.pr_number)
        cur = _current_iter(labels)

        if cur >= data.max_iters:
            self._gh.comment_on_pr(
                data.repo,
                data.pr_number,
                f"🧯 Достигнут лимит итераций ({data.max_iters}). Останавливаюсь.",
            )
            return "STOP_LIMIT"

        comments = self._gh.list_pr_comments(data.repo, data.pr_number)
        verdict = _extract_verdict(comments)
        if verdict != "FIX":
            return "NO_FIX_NEEDED"

        # bump label
        new_iter = cur + 1
        kept = [label for label in labels if not _ITER_RE.match(label)]
        kept.append(f"sdlc-iter-{new_iter}")
        self._gh.set_pr_labels(data.repo, data.pr_number, kept)

        # minimal “fix” placeholder: update artifact to show iteration happened
        marker_path = Path(".sdlc_agent") / f"fix_iteration_{new_iter}.md"
        marker_path.parent.mkdir(parents=True, exist_ok=True)
        marker_path.write_text(
            f"# Итерация исправлений {new_iter}\n\n" f"PR #{data.pr_number}\n",
            encoding="utf-8",
        )

        # Use git to commit this change and push to existing branch.
        # We need PR head ref; easiest: read PR and push to its head branch.
        pr = self._gh.get_pull(data.repo, data.pr_number)
        head_ref = pr.head.ref

        CodeAgent._run(["git", "fetch", "origin", head_ref])
        CodeAgent._run(["git", "checkout", "-B", head_ref, f"origin/{head_ref}"])

        CodeAgent._run(["git", "add", str(marker_path)])
        CodeAgent._run(
            ["git", "commit", "-m", f"chore: итерация исправлений {new_iter}"],
            allow_fail=True,
        )
        CodeAgent._run(["git", "push", "origin", head_ref])

        self._gh.comment_on_pr(
            data.repo,
            data.pr_number,
            f"✅ Запустил итерацию исправлений {new_iter}. Жду CI/ревью.",
        )
        return "FIX_PUSHED"
