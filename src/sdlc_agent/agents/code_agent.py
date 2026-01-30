from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sdlc_agent.agents.tool_loop import ToolLoopError, run_tool_loop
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
    """
    Code Agent (CLI + webhook usage):
    - reads Issue
    - checks out branch
    - uses LLM to drive tools (list/read/write/run_shell)
    - runs quality gates (ruff/black/mypy/pytest)
    - creates PR
    """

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

        # Always write trace so reviewer can see what happened
        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())
        git.add_all()
        git.commit(f"chore: tool trace for Issue #{data.issue_number}")

        if not ok:
            md = [
                f"# Issue #{data.issue_number}",
                "",
                "Не удалось автоматически решить задачу за лимит итераций.",
                "См. `.sdlc_agent/tool_trace.json` в ветке PR.",
                "",
                "## Текст Issue",
                issue_text,
                "",
            ]
            files.write_file(f".sdlc_agent/issue_{data.issue_number}.md", "\n".join(md))
            git.add_all()
            git.commit(f"chore: scaffold work for Issue #{data.issue_number}")

        # Push branch for PR (set upstream on first push)
        git.push_set_upstream("origin", branch_name)

        pr_title = f"Issue #{data.issue_number}: {issue.title}"
        pr_body = (
            f"Автоматический PR для Issue #{data.issue_number}.\n\n"
            f"- Ветка: `{branch_name}`\n"
            f"- Лимит итераций: {data.max_attempts}\n\n"
            "См. `.sdlc_agent/tool_trace.json` для деталей."
        )
        pr = self._gh.create_pr(
            repo_full_name=data.repo,
            title=pr_title,
            body=pr_body,
            head=branch_name,
            base=data.base_branch,
        )

        if not ok:
            self._gh.comment_on_pr(
                data.repo,
                pr.number,
                "Не удалось применить изменения/пройти проверки с первой попытки. "
                "См. `.sdlc_agent/tool_trace.json` в ветке PR.",
            )

        return pr.html_url

    def fix_pr(self, data: FixPrInput) -> None:
        """
        Fix loop hook (best-effort).
        Webhook service can call this when reviewer requests changes.
        For now it re-runs the attempt with PR comments as feedback.
        """
        pr = self._gh.get_pull(data.repo, data.pr_number)
        branch_name = pr.head.ref

        trace = ToolTrace()
        files = FileTools(root=Path("."), trace=trace)
        shell = ShellTools(trace=trace)
        git = GitTools(root=Path("."), shell=shell, trace=trace)

        git.fetch("origin", pr.base.ref)
        git.checkout(branch_name)

        feedback = "\n".join(self._gh.list_pr_comments(data.repo, data.pr_number))[-8000:]

        ok = self._attempt_fix(
            issue_text="",
            reviewer_feedback=feedback,
            max_attempts=data.max_attempts,
            files=files,
            shell=shell,
            git=git,
        )

        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())
        git.add_all()
        git.commit(f"chore: tool trace for PR #{data.pr_number}")

        if ok:
            git.push("origin", branch_name)
        else:
            self._gh.comment_on_pr(
                data.repo,
                data.pr_number,
                "Не удалось выполнить исправления в лимит итераций. "
                "См. `.sdlc_agent/tool_trace.json`.",
            )

    def _attempt_fix(
        self,
        *,
        issue_text: str,
        reviewer_feedback: str,
        max_attempts: int,
        files: FileTools,
        shell: ShellTools,
        git: GitTools,
    ) -> bool:
        ctx = collect_repo_context(files=files)
        system_prompt = self._system_prompt()
        base_user_prompt = self._user_prompt(
            issue_text=issue_text,
            reviewer_feedback=reviewer_feedback,
            ctx_tree=ctx.tree,
            ctx_snippets=ctx.snippets,
        )

        def tool_runner(tool: str, args: dict[str, Any]) -> str:
            if tool == "list_files":
                glob = str(args.get("glob", ""))
                if not glob:
                    raise ValueError("list_files: missing glob")
                return "\n".join(files.list_files(glob))

            if tool == "read_file":
                path = str(args.get("path", ""))
                if not path:
                    raise ValueError("read_file: missing path")
                max_chars = int(args.get("max_chars", 4000))
                return files.read_file(path, max_chars=max_chars)

            if tool == "write_file":
                path = str(args.get("path", ""))
                content = args.get("content")
                if not path or not isinstance(content, str):
                    raise ValueError("write_file: need path and string content")
                files.write_file(path, content)
                return "OK"

            if tool == "run_shell":
                cmd = str(args.get("cmd", ""))
                if not cmd:
                    raise ValueError("run_shell: missing cmd")
                timeout_sec = int(args.get("timeout_sec", 600))
                return shell.run(cmd, timeout_sec=timeout_sec)

            raise ValueError(f"Unknown tool: {tool}")

        user_prompt = base_user_prompt
        for attempt in range(1, max_attempts + 1):
            try:
                ok, _results, summary, last_llm_text = run_tool_loop(
                    llm=self._llm,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    tool_runner=tool_runner,
                    max_turns=8,
                )
            except ToolLoopError as e:
                ok = False
                summary = str(e)
                last_llm_text = ""

            gates_ok, gates_out = self._run_quality_gates(shell)

            files.write_file(
                f".sdlc_agent/attempt_{attempt}.md",
                self._format_attempt_md(
                    attempt=attempt,
                    llm_summary=summary,
                    llm_raw_tail=last_llm_text[-2000:] if last_llm_text else "",
                    gates_ok=gates_ok,
                    gates_output=gates_out,
                ),
            )

            if ok and gates_ok:
                git.add_all()
                git.commit(f"feat: solve issue (attempt {attempt})")
                return True

            user_prompt = (
                base_user_prompt
                + "\n\n"
                + f"Попытка {attempt} не прошла.\n"
                + "Вывод проверок:\n"
                + gates_out
                + "\n\n"
                + "Исправь проблему. Верни JSON steps."
            )

        return False

    @staticmethod
    def _run_quality_gates(shell: ShellTools) -> tuple[bool, str]:
        cmds = [
            "ruff check .",
            "black --check .",
            "mypy .",
            "pytest",
        ]

        outputs: list[str] = []
        ok = True
        for c in cmds:
            try:
                out = shell.run(c, timeout_sec=900)
                outputs.append(f"$ {c}\n{out}\n")
            except Exception as e:  # noqa: BLE001
                ok = False
                outputs.append(f"$ {c}\nFAILED: {e}\n")
        return ok, "\n".join(outputs).strip()

    @staticmethod
    def _system_prompt() -> str:
        return (
            "Ты — Coding Agent (автоматизированный разработчик) внутри GitHub.\n"
            "Твоя цель: реализовать задачу из Issue в текущем репозитории так,\n"
            "чтобы прошли проверки.\n\n"
            "Доступные инструменты:\n"
            "- list_files(glob): список файлов по glob\n"
            "- read_file(path, max_chars): чтение файла\n"
            "- write_file(path, content): запись файла\n"
            "  (создавай директории при необходимости)\n"
            "- run_shell(cmd, timeout_sec): запуск команд\n"
            "  (разрешены: ruff/black/mypy/pytest/python/pip/git)\n\n"
            "Правила:\n"
            "1) Делай маленькие изменения, проверяй себя.\n"
            "2) Обязательно добейся зелёных проверок: ruff, black --check, mypy, pytest.\n"
            "3) Не изменяй зависимости без необходимости.\n"
            "4) Возвращай СТРОГО JSON без любого текста вокруг.\n\n"
            "Формат ответа:\n"
            "{\n"
            '  "steps": [{"tool": "...", "args": {...}}, ...],\n'
            '  "done": false,\n'
            '  "summary": "коротко что сделано"\n'
            "}\n"
            "Когда всё готово и проверки зелёные: done=true.\n"
        )

    @staticmethod
    def _user_prompt(
        *,
        issue_text: str,
        reviewer_feedback: str,
        ctx_tree: str,
        ctx_snippets: str,
    ) -> str:
        parts: list[str] = []
        if issue_text.strip():
            parts.append("Issue:\n" + issue_text.strip())
        if reviewer_feedback.strip():
            parts.append("Замечания Reviewer/комментарии PR:\n" + reviewer_feedback.strip())

        parts.append("Дерево файлов (частично):\n" + (ctx_tree.strip() or "<empty>"))
        parts.append("Сниппеты (частично):\n" + (ctx_snippets.strip() or "<empty>"))

        parts.append(
            "Сначала изучи репозиторий, затем реализуй изменения, затем запусти проверки.\n"
            "Если проверки упали — исправь и повтори.\n"
            "Верни JSON steps."
        )

        return "\n\n---\n\n".join(parts)

    @staticmethod
    def _format_attempt_md(
        *,
        attempt: int,
        llm_summary: str,
        llm_raw_tail: str,
        gates_ok: bool,
        gates_output: str,
    ) -> str:
        status = "SUCCESS" if gates_ok else "FAIL"
        lines: list[str] = []
        lines.append(f"# Attempt {attempt} ({status})")
        lines.append("")
        lines.append("## LLM summary")
        lines.append(llm_summary or "<empty>")
        lines.append("")
        if llm_raw_tail.strip():
            lines.append("## LLM raw tail (last ~2000 chars)")
            lines.append("```")
            lines.append(llm_raw_tail)
            lines.append("```")
            lines.append("")
        lines.append("## Quality gates output")
        lines.append("```")
        lines.append(gates_output or "<empty>")
        lines.append("```")
        return "\n".join(lines)
