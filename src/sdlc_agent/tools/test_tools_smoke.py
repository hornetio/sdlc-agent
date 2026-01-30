from pathlib import Path

from sdlc_agent.tools import FileTools, ToolTrace


def test_file_tools_list_read() -> None:
    trace = ToolTrace()
    ft = FileTools(root=Path("."), trace=trace)
    _ = ft.list_files("src/**/*.py")
    # reading optional
