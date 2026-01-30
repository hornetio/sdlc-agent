from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Workspace:
    path: Path

    def cleanup(self) -> None:
        shutil.rmtree(self.path, ignore_errors=True)


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    r = subprocess.run(
        cmd, check=False, text=True, capture_output=True, cwd=str(cwd) if cwd else None
    )
    if r.returncode != 0:
        raise RuntimeError(
            "Command failed: "
            + " ".join(cmd)
            + "\nSTDOUT:\n"
            + (r.stdout or "")
            + "\nSTDERR:\n"
            + (r.stderr or "")
        )


def clone_repo_with_token(repo_full_name: str, token: str, ref: str | None = None) -> Workspace:
    """
    Clones repo using installation token into a temp dir.
    """
    tmp_root = Path(tempfile.mkdtemp(prefix="sdlc-agent-"))
    repo_dir = tmp_root / repo_full_name.replace("/", "__")
    url = f"https://x-access-token:{token}@github.com/{repo_full_name}.git"

    _run(["git", "clone", url, str(repo_dir)])
    if ref:
        _run(["git", "checkout", ref], cwd=repo_dir)

    # Make sure git has identity (for commits)
    _run(["git", "config", "user.name", os.getenv("GIT_USER_NAME", "sdlc-agent-bot")], cwd=repo_dir)
    _run(
        [
            "git",
            "config",
            "user.email",
            os.getenv("GIT_USER_EMAIL", "sdlc-agent-bot@users.noreply.github.com"),
        ],
        cwd=repo_dir,
    )

    return Workspace(path=repo_dir)
