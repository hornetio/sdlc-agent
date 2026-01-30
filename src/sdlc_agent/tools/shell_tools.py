from __future__ import annotations

import subprocess
from dataclasses import dataclass

from sdlc_agent.tools.trace import ToolTrace

_ALLOWED_PREFIXES = (
    "ruff ",
    "black ",
    "mypy ",
    "pytest",
    "python ",
    "pip ",
    "git ",
)


@dataclass
class ShellTools:
    trace: ToolTrace

    def run(self, cmd: str, timeout_sec: int = 600) -> str:
        if not cmd.startswith(_ALLOWED_PREFIXES):
            raise ValueError(f"Command not allowed: {cmd}")

        r = subprocess.run(
            cmd,
            shell=True,
            check=False,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
        )
        out = (r.stdout or "") + ("\n" + r.stderr if r.stderr else "")
        out = out.strip()
        self.trace.add("run_shell", {"cmd": cmd, "timeout_sec": timeout_sec}, out)
        if r.returncode != 0:
            raise RuntimeError(f"Command failed ({r.returncode}): {cmd}\n{out}")
        return out
