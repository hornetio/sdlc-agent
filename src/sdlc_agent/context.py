from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RepoContext:
    tree: str
    snippets: str


def _safe_read_text(path: Path, max_chars: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return ""
    if len(text) > max_chars:
        return text[:max_chars] + "\n...TRUNCATED..."
    return text


def collect_repo_context(
    root: Path | str = ".",
    include_dirs: tuple[str, ...] = ("src", "tests"),
    include_files: tuple[str, ...] = ("README.md", "pyproject.toml", "ruff.toml"),
    max_files: int = 25,
    max_chars_per_file: int = 2000,
) -> RepoContext:
    root_path = Path(root)

    # tree (lightweight)
    lines: list[str] = []
    for d in include_dirs:
        p = root_path / d
        if not p.exists():
            continue
        for fp in sorted(p.rglob("*")):
            if fp.is_dir():
                continue
            rel = fp.relative_to(root_path).as_posix()
            if "/__pycache__/" in f"/{rel}/" or rel.endswith(".pyc"):
                continue
            lines.append(rel)
            if len(lines) >= 200:
                break
    tree = "\n".join(lines)

    # snippets
    snippets_parts: list[str] = []
    # explicit files first
    for fname in include_files:
        fp = root_path / fname
        if fp.exists() and fp.is_file():
            snippets_parts.append(f"=== {fname} ===\n{_safe_read_text(fp, max_chars_per_file)}")

    # then selected files from include dirs
    count = 0
    for d in include_dirs:
        p = root_path / d
        if not p.exists():
            continue
        for fp in sorted(p.rglob("*")):
            if fp.is_dir():
                continue
            rel = fp.relative_to(root_path).as_posix()
            if rel.endswith((".png", ".jpg", ".jpeg", ".gif", ".zip", ".pdf")):
                continue
            if "/__pycache__/" in f"/{rel}/" or rel.endswith(".pyc"):
                continue
            if count >= max_files:
                break
            text = _safe_read_text(fp, max_chars_per_file)
            if not text.strip():
                continue
            snippets_parts.append(f"=== {rel} ===\n{text}")
            count += 1

    snippets = "\n\n".join(snippets_parts).strip()
    return RepoContext(tree=tree, snippets=snippets)
