from pathlib import Path

from sdlc_agent.context import collect_repo_context
from sdlc_agent.tools import FileTools, ToolTrace


def test_collect_repo_context() -> None:
    trace = ToolTrace()
    files = FileTools(root=Path("."), trace=trace)
    ctx = collect_repo_context(files=files, max_files=1, max_chars_per_file=200)
    assert isinstance(ctx.tree, str)
    assert isinstance(ctx.snippets, str)
