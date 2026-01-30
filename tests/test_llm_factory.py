from sdlc_agent.config import Settings
from sdlc_agent.llm import build_llm_client
from sdlc_agent.llm.mock import MockLLMClient


def test_build_llm_client_mock_default() -> None:
    settings = Settings(llm_provider="mock")
    client = build_llm_client(settings)
    assert isinstance(client, MockLLMClient)
