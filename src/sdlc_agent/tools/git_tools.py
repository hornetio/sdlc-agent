from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.tools.shell_tools import ShellTools
from sdlc_agent.tools.trace import ToolTrace


@dataclass
class GitTools:
    root: Path
    shell: ShellTools
    trace: ToolTrace

    def reset_hard(self) -> None:
        self.shell.run("git reset --hard")
        self.trace.add("git_reset_hard", {}, "OK")

    def checkout(self, ref: str) -> None:
        self.shell.run(f"git checkout {ref}")
        self.trace.add("git_checkout", {"ref": ref}, "OK")

    def checkout_new_branch(self, name: str) -> None:
        self.shell.run(f"git checkout -B {name}")
        self.trace.add("git_checkout_new_branch", {"name": name}, "OK")

    def fetch(self, remote: str, ref: str) -> None:
        self.shell.run(f"git fetch {remote} {ref}")
        self.trace.add("git_fetch", {"remote": remote, "ref": ref}, "OK")

    def pull_ff_only(self, remote: str, branch: str) -> None:
        self.shell.run(f"git pull --ff-only {remote} {branch}")
        self.trace.add("git_pull_ff_only", {"remote": remote, "branch": branch}, "OK")

    def add_all(self) -> None:
        self.shell.run("git add -A")
        self.trace.add("git_add_all", {}, "OK")

    def commit(self, message: str) -> None:
        try:
            self.shell.run(f'git commit -m "{message}"')
            self.trace.add("git_commit", {"message": message}, "OK")
        except Exception as e:  # noqa: BLE001
            # "nothing to commit" — не считаем ошибкой
            msg = str(e)
            self.trace.add("git_commit", {"message": message}, msg)
            if "nothing to commit" in msg.lower():
                return
            raise

    def status_porcelain(self) -> str:
        out = self.shell.run("git status --porcelain", timeout_sec=120)
        self.trace.add("git_status_porcelain", {}, out)
        return out

    def push_set_upstream(self, remote: str, branch: str) -> None:
        self.shell.run(f"git push -u {remote} {branch}", timeout_sec=600)
        self.trace.add("git_push_set_upstream", {"remote": remote, "branch": branch}, "OK")

    def push(self, remote: str, branch: str) -> None:
        self.shell.run(f"git push {remote} {branch}", timeout_sec=600)
        self.trace.add("git_push", {"remote": remote, "branch": branch}, "OK")
