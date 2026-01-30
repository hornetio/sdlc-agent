from __future__ import annotations

from dataclasses import dataclass

from sdlc_agent.tools.file_tools import FileTools


@dataclass(frozen=True)
class RepoContext:
    tree: str
    snippets: str


def collect_repo_context(
    files: FileTools,
    max_tree_files: int = 200,
    max_snippet_files: int = 12,
    max_chars_per_file: int = 2000,
) -> RepoContext:
    """
    Simple + stable context:
    - tree: list of src/tests files
    - snippets: a handful of important files (pyproject, README, plus a few src/tests)
    """
    tree_paths: list[str] = []
    for g in ("src/**/*.py", "tests/**/*.py"):
        tree_paths.extend(files.list_files(g)[:max_tree_files])

    tree = "\n".join(tree_paths).strip()

    preferred = []
    for p in ("pyproject.toml", "README.md"):
        if (files.root / p).exists():
            preferred.append(p)

    # Add a few code files as snippets
    code_candidates = []
    code_candidates.extend(files.list_files("src/**/*.py")[: max_snippet_files * 2])
    code_candidates.extend(files.list_files("tests/**/*.py")[: max_snippet_files * 2])

    picked: list[str] = []
    for p in preferred + code_candidates:
        if p not in picked and (files.root / p).exists():
            picked.append(p)
        if len(picked) >= max_snippet_files:
            break

    parts: list[str] = []
    for p in picked:
        text = files.read_file(p, max_chars=max_chars_per_file).strip()
        if text:
            parts.append(f"=== {p} ===\n{text}")

    snippets = "\n\n".join(parts).strip()
    return RepoContext(tree=tree, snippets=snippets)
