from sdlc_agent.context import collect_repo_context


def test_collect_repo_context() -> None:
    ctx = collect_repo_context(max_files=1, max_chars_per_file=200)
    assert isinstance(ctx.tree, str)
    assert isinstance(ctx.snippets, str)
