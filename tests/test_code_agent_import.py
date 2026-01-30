from sdlc_agent.agents.code_agent import CodeAgent, CodeAgentInput


def test_imports() -> None:
    assert CodeAgent is not None
    assert CodeAgentInput is not None
