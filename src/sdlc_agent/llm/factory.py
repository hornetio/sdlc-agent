from __future__ import annotations

from sdlc_agent.config import Settings

from .base import LLMClient, LLMError
from .mock import MockLLMClient
from .openai_compat import OpenAICompatClient, OpenAICompatConfig


def build_llm_client(settings: Settings) -> LLMClient:
    provider = (settings.llm_provider or "mock").lower()

    if provider == "mock":
        return MockLLMClient()

    if provider in {"openai_compat", "openai-compatible", "openai"}:
        cfg = OpenAICompatConfig(
            api_key=settings.llm_api_key or "",
            base_url=settings.llm_base_url or "",
            model=settings.llm_model or "",
            temperature=settings.llm_temperature,
        )
        return OpenAICompatClient(cfg)

    raise LLMError(f"Unsupported LLM_PROVIDER: {provider}")
