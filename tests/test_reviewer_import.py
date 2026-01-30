from sdlc_agent.agents.reviewer_agent import ReviewerAgent, ReviewerInput


def test_reviewer_imports() -> None:
    assert ReviewerAgent is not None
    assert ReviewerInput is not None
