from __future__ import annotations

from dataclasses import dataclass

from sdlc_agent.tools.file_tools import FileTools


@dataclass(frozen=True)
class RepoContext:
    tree: str
    snippets: str


def collect_repo_context(
    files: FileTools,
    include_globs: tuple[str, ...] = (
        "src/**/*.py",
        "tests/**/*.py",
        "README.md",
        "pyproject.toml",
    ),
    max_files: int = 25,
    max_chars_per_file: int = 2000,
) -> RepoContext:
    all_paths: list[str] = []
    for g in include_globs:
        all_paths.extend(files.list_files(g) if ("*" in g or "?" in g) else [g])

    # unique, keep order
    seen: set[str] = set()
    uniq: list[str] = []
    for p in all_paths:
        if p not in seen:
            seen.add(p)
            uniq.append(p)

    picked = [p for p in uniq if (files.root / p).exists()][:max_files]

    tree_lines: list[str] = []
    for g in ("src/**/*.py", "tests/**/*.py"):
        for p in files.list_files(g)[:200]:
            tree_lines.append(p)
    tree = "\n".join(tree_lines)

    parts: list[str] = []
    for p in picked:
        if not (files.root / p).exists():
            continue
        text = files.read_file(p, max_chars=max_chars_per_file)
        if text.strip():
            parts.append(f"=== {p} ===\n{text}")

    snippets = "\n\n".join(parts).strip()
    return RepoContext(tree=tree, snippets=snippets)
