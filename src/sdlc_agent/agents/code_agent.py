from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.context import collect_repo_context
from sdlc_agent.github.client import GitHubClient
from sdlc_agent.llm.base import LLMClient
from sdlc_agent.tools import FileTools, GitTools, ShellTools, ToolTrace


@dataclass(frozen=True)
class CodeAgentInput:
    repo: str
    issue_number: int
    base_branch: str = "main"
    max_attempts: int = 3


@dataclass(frozen=True)
class FixPrInput:
    repo: str
    pr_number: int
    max_attempts: int = 3


_PATCH_RE = re.compile(
    r"\*\*\*\s*BEGIN PATCH\s*\n(?P<body>.*)\n\*\*\*\s*END PATCH\s*",
    re.DOTALL,
)


class CodeAgent:
    def __init__(self, gh: GitHubClient, llm: LLMClient) -> None:
        self._gh = gh
        self._llm = llm

    def run_issue(self, data: CodeAgentInput) -> str:
        issue = self._gh.get_issue(data.repo, data.issue_number)
        branch_name = f"agent/issue-{data.issue_number}"

        trace = ToolTrace()
        files = FileTools(root=Path("."), trace=trace)
        shell = ShellTools(trace=trace)
        git = GitTools(root=Path("."), shell=shell, trace=trace)

        git.fetch("origin", data.base_branch)
        git.checkout(data.base_branch)
        git.pull_ff_only("origin", data.base_branch)
        git.checkout_new_branch(branch_name)

        issue_text = f"{issue.title}\n\n{issue.body or ''}".strip()

        ok = self._attempt_fix(
            issue_text=issue_text,
            reviewer_feedback="",
            max_attempts=data.max_attempts,
            files=files,
            shell=shell,
            git=git,
        )

        # always write trace
        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())
        git.add_all()
        git.commit(f"chore: tool trace for Issue #{data.issue_number}")

        if not ok:
            # fallback: add visible scaffold file so PR exists
            files.write_file(
                f".sdlc_agent/issue_{data.issue_number}.md",
                (
                    f"# Issue #{data.issue_number}\n\n"
                    f"## Title\n{issue.title}\n\n"
                    f"## Body\n{issue.body or ''}\n"
                ),
            )

            git.add_all()
            git.commit(f"chore: scaffold work for Issue #{data.issue_number}")

        git.push("origin", branch_name, set_upstream=True)

        pr = self._gh.create_pr(
            repo_full_name=data.repo,
            title=f"Бот: решение Issue #{data.issue_number}",
            body=(
                f"Автоматически созданный PR для Issue #{data.issue_number}\n\n"
                f"Оригинальный Issue:\n\n> {issue.title}\n\n{issue.body or ''}\n"
            ),
            head=branch_name,
            base=data.base_branch,
        )

        if not ok:
            self._gh.comment_on_pr(
                data.repo,
                pr.number,
                "⚠️ Не удалось применить патч/пройти проверки с первой попытки. "
                "См. `.sdlc_agent/tool_trace.json` в ветке PR.",
            )

        return pr.html_url

    def fix_pr(self, data: FixPrInput) -> str:
        pr = self._gh.get_pull(data.repo, data.pr_number)

        trace = ToolTrace()
        files = FileTools(root=Path("."), trace=trace)
        shell = ShellTools(trace=trace)
        git = GitTools(root=Path("."), shell=shell, trace=trace)

        head_ref = pr.head.ref
        git.fetch("origin", head_ref)
        git.checkout_new_branch(head_ref)
        git.pull_ff_only("origin", head_ref)

        # try to find issue number inside PR title/body
        issue_number = _extract_issue_number(pr.title) or _extract_issue_number(pr.body)
        issue_text = ""
        if issue_number is not None:
            issue = self._gh.get_issue(data.repo, issue_number)
            issue_text = f"{issue.title}\n\n{issue.body or ''}".strip()

        reviewer_feedback = _latest_reviewer_feedback(self._gh, data.repo, data.pr_number)

        ok = self._attempt_fix(
            issue_text=issue_text,
            reviewer_feedback=reviewer_feedback,
            max_attempts=data.max_attempts,
            files=files,
            shell=shell,
            git=git,
        )

        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())
        git.add_all()
        git.commit("chore: update tool trace")

        if ok:
            git.push("origin", head_ref)
            self._gh.comment_on_pr(
                data.repo,
                data.pr_number,
                "✅ Применил исправления и обновил PR. Запускаю следующий цикл CI/ревью.",
            )
            return "FIXED"
        git.push("origin", head_ref)
        self._gh.comment_on_pr(
            data.repo,
            data.pr_number,
            "⚠️ Не удалось пройти проверки за лимит попыток. " "См. `.sdlc_agent/tool_trace.json`.",
        )
        return "FAILED"

    def _attempt_fix(
        self,
        issue_text: str,
        reviewer_feedback: str,
        max_attempts: int,
        files: FileTools,
        shell: ShellTools,
        git: GitTools,
    ) -> bool:
        repo_ctx = collect_repo_context(files=files)

        last_error = ""
        for attempt in range(1, max_attempts + 1):
            git.reset_hard()

            prompt = _build_coder_prompt(
                issue_text=issue_text,
                reviewer_feedback=reviewer_feedback,
                repo_tree=repo_ctx.tree,
                repo_snippets=repo_ctx.snippets,
                last_error=last_error,
                attempt=attempt,
                max_attempts=max_attempts,
            )

            resp = self._llm.generate(prompt).text
            patch = _extract_patch(resp)
            if not patch:
                last_error = "LLM не вернул патч в требуемом формате."
                continue

            try:
                git.apply_patch(patch)
            except Exception as e:  # noqa: BLE001
                last_error = f"Не удалось применить patch: {e}"
                continue

            # run checks
            try:
                shell.run("ruff check .")
                shell.run("black --check .")
                shell.run("mypy .")
                shell.run("pytest")
            except Exception as e:  # noqa: BLE001
                last_error = str(e)
                continue

            git.add_all()
            git.commit("feat: автоматическое исправление по задаче")
            return True

        return False


def _extract_issue_number(text: str | None) -> int | None:
    if not text:
        return None
    m = re.search(r"(?:issue\s*)?#(\d+)", text, flags=re.IGNORECASE)
    if not m:
        return None
    return int(m.group(1))


def _latest_reviewer_feedback(gh: GitHubClient, repo: str, pr_number: int) -> str:
    comments = gh.list_pr_comments(repo, pr_number)
    for body in reversed(comments):
        if "SDLC_VERDICT:" in body:
            return body
    return ""


def _extract_patch(llm_text: str) -> str:
    m = _PATCH_RE.search(llm_text)
    if not m:
        return ""
    return m.group("body").strip() + "\n"


def _build_coder_prompt(
    issue_text: str,
    reviewer_feedback: str,
    repo_tree: str,
    repo_snippets: str,
    last_error: str,
    attempt: int,
    max_attempts: int,
) -> str:
    return (
        "Ты — автономный агент-разработчик.\n"
        "Тебе нужно внести изменения в репозиторий, чтобы решить задачу.\n"
        "Работай аккуратно: минимальные правки, тесты и линтеры должны проходить.\n\n"
        f"Попытка: {attempt}/{max_attempts}\n\n"
        "Описание задачи (Issue):\n"
        f"{issue_text}\n\n"
        "Замечания ревьюера (если есть):\n"
        f"{reviewer_feedback}\n\n"
        "Структура репозитория (частичная):\n"
        f"{repo_tree}\n\n"
        "Содержимое ключевых файлов (фрагменты):\n"
        f"{repo_snippets}\n\n"
        "Если в прошлой попытке была ошибка, учти её:\n"
        f"{last_error}\n\n"
        "Верни ТОЛЬКО unified diff (git patch) строго в формате:\n"
        "*** BEGIN PATCH\n"
        "<diff>\n"
        "*** END PATCH\n\n"
        "Никаких пояснений вне этого блока.\n"
    )
