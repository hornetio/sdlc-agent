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

    def apply_patch(self, diff_text: str) -> str:
        agent_dir = self.root / ".sdlc_agent"
        agent_dir.mkdir(parents=True, exist_ok=True)
        patch_path = agent_dir / "patch.diff"
        patch_path.write_text(diff_text, encoding="utf-8")

        try:
            self.shell.run("git apply --whitespace=fix .sdlc_agent/patch.diff")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            self.trace.add("git_apply", {"path": str(patch_path)}, msg)
            raise
        self.trace.add("git_apply", {"path": str(patch_path)}, "OK")
        return str(patch_path)

    def add_all(self) -> None:
        self.shell.run("git add -A")
        self.trace.add("git_add_all", {}, "OK")

    def commit(self, message: str) -> None:
        try:
            self.shell.run(f'git commit -m "{message}"')
            self.trace.add("git_commit", {"message": message}, "OK")
        except Exception as e:  # noqa: BLE001
            # allow no-op commit (nothing to commit)
            msg = str(e)
            self.trace.add("git_commit", {"message": message}, msg)

    def push(self, remote: str, branch: str) -> None:
        self.shell.run(f"git push {remote} {branch}")
        self.trace.add("git_push", {"remote": remote, "branch": branch}, "OK")

    def push_set_upstream(self, remote: str, branch: str) -> None:
        self.shell.run(f"git push --set-upstream {remote} {branch}")
        self.trace.add(
            "git_push_set_upstream",
            {"remote": remote, "branch": branch},
            "OK",
        )
