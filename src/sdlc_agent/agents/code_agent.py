from __future__ import annotations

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


class CodeAgent:
    """
    Minimal, predictable behavior:
    - always creates PR branch
    - tries to change repo using tool loop
    - runs quality gates
    - if LLM didn't change anything -> creates ONE report file to ensure PR exists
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

        ok, gates_ok, gates_out, llm_summary, llm_tail = self._attempt_fix(
            issue_text=issue_text,
            reviewer_feedback="",
            max_attempts=data.max_attempts,
            files=files,
            shell=shell,
            git=git,
        )

        changed = bool(git.status_porcelain().strip())

        # ВСЕГДА кладём trace (один файл, без attempt_*.md)
        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())

        # Если LLM не сделал изменений — делаем один "report commit", чтобы PR точно создался.
        if not changed:
            report = self._render_report_md(
                header=f"Issue #{data.issue_number}: {issue.title}",
                issue_text=issue_text,
                llm_summary=llm_summary,
                llm_tail=llm_tail,
                gates_ok=gates_ok,
                gates_out=gates_out,
                note=(
                    "LLM не внесла изменений в файлы репозитория. "
                    "Этот файл создан автоматически, чтобы PR был создан и был виден результат работы."
                ),
            )
            files.write_file(".sdlc_agent/agent_report.md", report)

        git.add_all()
        # один нормальный коммит
        git.commit(f"agent: issue #{data.issue_number}")

        # пушим ветку и создаём PR
        git.push_set_upstream("origin", branch_name)

        pr_title = f"Issue #{data.issue_number}: {issue.title}"
        pr_body = (
            f"Автоматический PR для Issue #{data.issue_number}.\n\n"
            f"- Ветка: `{branch_name}`\n"
            f"- Лимит итераций: {data.max_attempts}\n\n"
            f"- tool-loop ok: {ok}\n"
            f"- quality gates ok: {gates_ok}\n"
        )

        existing = self._gh.find_open_pr_by_head(data.repo, branch_name)
        if existing is not None:
            pr = existing
        else:
            pr = self._gh.create_pr(
                repo_full_name=data.repo,
                title=pr_title,
                body=pr_body,
                head=branch_name,
                base=data.base_branch,
            )

        status = "✅ SUCCESS" if (ok and gates_ok) else "⚠️ NEEDS WORK"
        self._gh.comment_on_pr(
            data.repo,
            pr.number,
            f"{status}\n\n## Quality gates\n```\n{gates_out}\n```\n",
        )

        return pr.html_url

    def fix_pr(self, data: FixPrInput) -> None:
        pr = self._gh.get_pull(data.repo, data.pr_number)
        branch_name = pr.head.ref

        trace = ToolTrace()
        files = FileTools(root=Path("."), trace=trace)
        shell = ShellTools(trace=trace)
        git = GitTools(root=Path("."), shell=shell, trace=trace)

        git.fetch("origin", pr.base.ref)
        git.checkout(branch_name)

        feedback = "\n\n".join(self._gh.list_pr_comments(data.repo, data.pr_number))[-8000:]

        ok, gates_ok, gates_out, llm_summary, llm_tail = self._attempt_fix(
            issue_text="",
            reviewer_feedback=feedback,
            max_attempts=data.max_attempts,
            files=files,
            shell=shell,
            git=git,
        )

        files.write_file(".sdlc_agent/tool_trace.json", trace.to_json())

        changed = bool(git.status_porcelain().strip())
        if not changed:
            # Если правок нет — всё равно коммитим отчёт в тот же PR-бренч
            report = self._render_report_md(
                header=f"Fix PR #{data.pr_number}",
                issue_text="",
                llm_summary=llm_summary,
                llm_tail=llm_tail,
                gates_ok=gates_ok,
                gates_out=gates_out,
                note="LLM не внесла изменений при попытке fix. Этот отчёт создан автоматически.",
            )
            files.write_file(".sdlc_agent/agent_report.md", report)

        git.add_all()
        git.commit(f"agent: fix pr #{data.pr_number}")
        git.push("origin", branch_name)

        status = "✅ FIXED" if (ok and gates_ok) else "⚠️ FIX FAILED"
        self._gh.comment_on_pr(
            data.repo,
            data.pr_number,
            f"{status}\n\n## Quality gates\n```\n{gates_out}\n```\n",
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
    ) -> tuple[bool, bool, str, str, str]:
        ctx = collect_repo_context(files=files)
        system_prompt = self._system_prompt()
        base_user_prompt = self._user_prompt(
            issue_text=issue_text,
            reviewer_feedback=reviewer_feedback,
            ctx_tree=ctx.tree,
            ctx_snippets=ctx.snippets,
        )

        def tool_runner(tool: str, args: dict[str, Any]) -> str:
            tool = tool.strip()

            # поддержим "repo_browser.*" на случай, если модель выдает такие имена
            if tool in {"list_files", "repo_browser.list_files"}:
                glob = str(args.get("glob", "")) or str(args.get("pattern", ""))
                if not glob:
                    raise ValueError("list_files: missing glob")
                return "\n".join(files.list_files(glob))

            if tool in {"read_file", "repo_browser.read_file"}:
                path = str(args.get("path", ""))
                if not path:
                    raise ValueError("read_file: missing path")
                max_chars = int(args.get("max_chars", 4000))
                return files.read_file(path, max_chars=max_chars)

            if tool in {"write_file", "repo_browser.write_file"}:
                path = str(args.get("path", ""))
                content = args.get("content")
                if not path or not isinstance(content, str):
                    raise ValueError("write_file: need path and string content")
                files.write_file(path, content)
                return "OK"

            if tool in {"run_shell", "shell.run"}:
                cmd = str(args.get("cmd", ""))
                if not cmd:
                    raise ValueError("run_shell: missing cmd")
                timeout_sec = int(args.get("timeout_sec", 600))
                return shell.run(cmd, timeout_sec=timeout_sec)

            raise ValueError(f"Unknown tool: {tool}")

        last_summary = ""
        last_raw_tail = ""
        tool_ok = False

        for attempt in range(1, max_attempts + 1):
            user_prompt = base_user_prompt + f"\n\nПопытка #{attempt}. Верни JSON."

            try:
                tool_ok, _results, summary, last_llm_text = run_tool_loop(
                    llm=self._llm,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    tool_runner=tool_runner,
                    max_turns=8,
                )
                last_summary = summary or ""
                last_raw_tail = (last_llm_text or "")[-2000:]
            except ToolLoopError as e:
                last_summary = str(e)
                last_raw_tail = ""

            gates_ok, gates_out = self._run_quality_gates(shell)
            changed = bool(git.status_porcelain().strip())

            if tool_ok and gates_ok and changed:
                return True, True, gates_out, last_summary, last_raw_tail

            # иначе добавим фидбек и продолжим
            base_user_prompt = (
                base_user_prompt
                + "\n\n---\n\n"
                "ПРЕДЫДУЩАЯ ПОПЫТКА НЕУСПЕШНА.\n"
                f"- tool-loop ok: {tool_ok}\n"
                f"- changes detected: {changed}\n"
                f"- quality gates ok: {gates_ok}\n\n"
                "ВЫВОД ПРОВЕРОК:\n"
                + gates_out
                + "\n\nСделай минимальный фикс. Верни JSON."
            )

        gates_ok, gates_out = self._run_quality_gates(shell)
        return tool_ok, gates_ok, gates_out, last_summary, last_raw_tail

    @staticmethod
    def _run_quality_gates(shell: ShellTools) -> tuple[bool, str]:
        cmds = ["ruff check .", "black --check .", "mypy .", "pytest"]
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
            "Ты — Coding Agent внутри GitHub.\n"
            "Цель: внести правки в репозиторий под Issue/feedback.\n\n"
            "Инструменты:\n"
            "- list_files(glob)\n"
            "- read_file(path, max_chars)\n"
            "- write_file(path, content)\n"
            "- run_shell(cmd, timeout_sec)\n\n"
            "ВАЖНО: чтобы PR можно было создать, нужно реально изменить файлы (write_file).\n"
            "Отвечай строго JSON без текста вокруг.\n\n"
            "{\n"
            '  "steps": [{"tool": "write_file", "args": {"path": "...", "content": "..."}}],\n'
            '  "done": false,\n'
            '  "summary": "что сделал"\n'
            "}\n"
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
            parts.append("ISSUE:\n" + issue_text.strip())
        if reviewer_feedback.strip():
            parts.append("REVIEWER FEEDBACK / PR COMMENTS:\n" + reviewer_feedback.strip())

        parts.append("FILES TREE (partial):\n" + (ctx_tree.strip() or "<empty>"))
        parts.append("SNIPPETS (partial):\n" + (ctx_snippets.strip() or "<empty>"))

        parts.append(
            "Сделай минимальные правки для решения задачи.\n"
            "Обязательно используй write_file хотя бы один раз.\n"
            "Затем (по возможности) запусти run_shell: ruff или pytest.\n"
            "Верни JSON.\n"
        )

        return "\n\n---\n\n".join(parts)

    @staticmethod
    def _render_report_md(
        *,
        header: str,
        issue_text: str,
        llm_summary: str,
        llm_tail: str,
        gates_ok: bool,
        gates_out: str,
        note: str,
    ) -> str:
        status = "OK" if gates_ok else "FAIL"
        lines: list[str] = []
        lines.append(f"# {header}")
        lines.append("")
        lines.append(f"**report_status:** {status}")
        lines.append("")
        lines.append("## Note")
        lines.append(note)
        lines.append("")
        if issue_text.strip():
            lines.append("## Issue")
            lines.append("```")
            lines.append(issue_text.strip())
            lines.append("```")
            lines.append("")
        lines.append("## LLM summary")
        lines.append(llm_summary or "<empty>")
        lines.append("")
        if llm_tail.strip():
            lines.append("## LLM raw tail")
            lines.append("```")
            lines.append(llm_tail)
            lines.append("```")
            lines.append("")
        lines.append("## Quality gates")
        lines.append("```")
        lines.append(gates_out or "<empty>")
        lines.append("```")
        return "\n".join(lines)
