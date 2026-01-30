from __future__ import annotations

import re
from dataclasses import dataclass


class DiffLoopError(RuntimeError):
    pass


@dataclass(frozen=True)
class DiffPlan:
    diff: str
    summary: str


_DIFF_FENCE_RE = re.compile(r"```(?:diff|patch)\s*(?P<body>[\s\S]*?)\s*```", re.IGNORECASE)
_DIFF_START_RE = re.compile(r"(?m)^(diff --git |--- a/|\+\+\+ b/)")


def extract_unified_diff(text: str) -> str | None:
    """
    Best-effort extraction of unified diff:
    1) ```diff ... ```
    2) from first line that looks like diff --git / --- a/ / +++ b/
    """
    m = _DIFF_FENCE_RE.search(text or "")
    if m:
        body = (m.group("body") or "").strip()
        if _DIFF_START_RE.search(body):
            return body

    t = (text or "").strip()
    m2 = _DIFF_START_RE.search(t)
    if not m2:
        return None
    return t[m2.start() :].strip()


def build_patch_prompt(*, issue_text: str, ctx_tree: str, ctx_snippets: str, gates_out: str) -> str:
    parts: list[str] = []
    parts.append("Ты — Coding Agent. Тебе нужно внести изменения в репозиторий по Issue.")
    parts.append("")
    parts.append("Требование (Issue):")
    parts.append(issue_text.strip() or "<empty>")
    parts.append("")
    parts.append("Контекст репозитория (дерево):")
    parts.append(ctx_tree.strip() or "<empty>")
    parts.append("")
    parts.append("Сниппеты важных файлов:")
    parts.append(ctx_snippets.strip() or "<empty>")
    parts.append("")
    if gates_out.strip():
        parts.append("Текущие результаты проверок (последний прогон):")
        parts.append(gates_out.strip())
        parts.append("")

    parts.append(
        "Сгенерируй ПАТЧ в формате unified diff, который реализует задачу.\n"
        "Правила:\n"
        "- Верни ТОЛЬКО unified diff (желательно в ```diff``` блоке).\n"
        "- Не пиши объяснений вокруг.\n"
        "- Патч должен быть минимальным.\n"
        "- После применения патча должны проходить: ruff, black --check, mypy, pytest.\n"
    )
    return "\n".join(parts)


def build_fix_patch_prompt(
    *, issue_text: str, ctx_tree: str, ctx_snippets: str, gates_out: str
) -> str:
    parts: list[str] = []
    parts.append("Ты — Coding Agent. Предыдущая попытка не прошла проверки.")
    parts.append("")
    parts.append("Issue:")
    parts.append(issue_text.strip() or "<empty>")
    parts.append("")
    parts.append("Контекст репозитория (дерево):")
    parts.append(ctx_tree.strip() or "<empty>")
    parts.append("")
    parts.append("Сниппеты важных файлов:")
    parts.append(ctx_snippets.strip() or "<empty>")
    parts.append("")
    parts.append("Вывод проверок (ошибки):")
    parts.append(gates_out.strip() or "<empty>")
    parts.append("")
    parts.append(
        "Сгенерируй ИСПРАВЛЯЮЩИЙ патч в формате unified diff.\n"
        "Правила:\n"
        "- Верни ТОЛЬКО unified diff (желательно в ```diff``` блоке).\n"
        "- Не пиши объяснений.\n"
        "- Можно менять только то, что нужно для исправления.\n"
    )
    return "\n".join(parts)


def parse_diff_plan(text: str) -> DiffPlan:
    diff = extract_unified_diff(text)
    if not diff:
        raise DiffLoopError("LLM не вернула unified diff.")
    # summary optional; keep a short tail of raw response if needed
    summary = "patch generated"
    return DiffPlan(diff=diff, summary=summary)
