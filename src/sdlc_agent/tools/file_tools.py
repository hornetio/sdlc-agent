from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sdlc_agent.tools.trace import ToolTrace


@dataclass
class FileTools:
    root: Path
    trace: ToolTrace

    def list_files(self, glob: str) -> list[str]:
        files = sorted([p.as_posix() for p in self.root.glob(glob) if p.is_file()])
        self.trace.add("list_files", {"glob": glob}, files[:200])
        return files

    def read_file(self, path: str, max_chars: int = 4000) -> str:
        fp = self.root / path
        text = fp.read_text(encoding="utf-8", errors="ignore")
        if len(text) > max_chars:
            text = text[:max_chars] + "\n...TRUNCATED..."
        self.trace.add("read_file", {"path": path, "max_chars": max_chars}, text)
        return text

    def write_file(self, path: str, content: str) -> None:
        fp = self.root / path
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
        self.trace.add("write_file", {"path": path, "len": len(content)}, "OK")
