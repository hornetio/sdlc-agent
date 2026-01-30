from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.context import collect_repo_context
from sdlc_agent.github.client import GitHubClient
from sdlc_agent.github.reviewing import extract_issue_number
from sdlc_agent.llm.base import LLMClient
from sdlc_agent.tools import FileTools, ToolTrace


@dataclass(frozen=True)
class ReviewerInput:
    repo: str
    pr_number: int
    ci_conclusion: str | None = None  # success|failure|cancelled|... best-effort


class ReviewerAgent:
    def __init__(self, gh: GitHubClient, llm: LLMClient) -> None:
        self._gh = gh
        self._llm = llm

    def run(self, data: ReviewerInput) -> None:
        pr = self._gh.get_pull(data.repo, data.pr_number)

        issue_number = extract_issue_number(pr.title) or extract_issue_number(pr.body)
        issue_text = ""
        if issue_number is not None:
            issue = self._gh.get_issue(data.repo, issue_number)
            issue_text = f"Issue #{issue_number}: {issue.title}\n\n{issue.body or ''}".strip()

        pr_files = list(pr.get_files())
        changes_preview_parts: list[str] = []
        for f in pr_files[:20]:
            patch = getattr(f, "patch", "") or ""
            if len(patch) > 2000:
                patch = patch[:2000] + "\n...TRUNCATED..."
            changes_preview_parts.append(
                f"FILE: {f.filename}\n"
                f"STATUS: {f.status}\n"
                f"ADD:{f.additions} DEL:{f.deletions}\n"
                f"PATCH:\n{patch}"
            )

        changes_preview = "\n\n---\n\n".join(changes_preview_parts).strip()

        # NEW: repo context from checked-out workspace (Actions has full repo)
        trace = ToolTrace()
        repo_files = FileTools(root=Path("."), trace=trace)
        repo_ctx = collect_repo_context(files=repo_files)
        ci = (data.ci_conclusion or "").strip() or "unknown"
        prompt = self._build_prompt(
            issue_text=issue_text,
            ci_conclusion=ci,
            changes=changes_preview,
            repo_tree=repo_ctx.tree,
            repo_snippets=repo_ctx.snippets,
        )

        llm_text = self._llm.generate(prompt).text
        comment_md = self._format_comment(ci_conclusion=ci, llm_text=llm_text)

        self._gh.comment_on_pr(data.repo, data.pr_number, comment_md)
        self._gh.review_pr(data.repo, data.pr_number, comment_md)

    @staticmethod
    def _build_prompt(
        issue_text: str,
        ci_conclusion: str,
        changes: str,
        repo_tree: str,
        repo_snippets: str,
    ) -> str:
        return (
            "Ты — автоматизированный ревьюер кода.\n"
            "Цель: проверить соответствие PR требованиям из Issue и учесть результат CI.\n"
            "Выдай отчёт на русском.\n\n"
            f"Результат CI: {ci_conclusion}\n\n"
            "Требования из Issue (могут быть пустыми):\n"
            f"{issue_text}\n\n"
            "Структура репозитория (частичная):\n"
            f"{repo_tree}\n\n"
            "Содержимое ключевых файлов (фрагменты):\n"
            f"{repo_snippets}\n\n"
            "Изменения в PR (превью diff):\n"
            f"{changes}\n\n"
            "Верни markdown-отчёт со структурами:\n"
            "1) Краткое резюме\n"
            "2) Покрытие требований (списком)\n"
            "3) Замечания (блокеры / предупреждения / рекомендации)\n"
            "4) Следующие шаги\n\n"
            "В конце добавь ОДНУ строку строго в формате:\n"
            "SDLC_VERDICT: APPROVE|FIX\n"
            "Где FIX = нужны исправления (есть блокеры или CI не зелёный).\n"
        )

    @staticmethod
    def _format_comment(ci_conclusion: str, llm_text: str) -> str:
        header = f"## 🤖 Отчёт AI Reviewer\n\n**CI:** `{ci_conclusion}`\n\n"
        note = ""
        if ci_conclusion not in {"success", "neutral"}:
            note = (
                "\n> ⚠️ CI не зелёный. Сначала исправьте падения CI; "
                "часть замечаний ниже может быть вторичной.\n"
            )
        return header + note + "\n" + llm_text.strip()
