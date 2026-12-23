"""Factory resolving the configured LLMProvider."""

from app.adapters.llm.anthropic import AnthropicLLM
from app.adapters.llm.mock import MockGroundedLLM
from app.adapters.llm.openai_compat import OpenAICompatibleLLM
from app.config import Settings
from app.domain.errors import ExternalDependencyError
from app.domain.ports import LLMProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Instantiate the configured LLMProvider adapter."""
    provider = settings.llm_provider
    if provider == "mock":
        return MockGroundedLLM()
    if provider == "openai":
        return OpenAICompatibleLLM(
            api_url=settings.llm_api_url,
            api_key=settings.llm_api_key or "",
            model=settings.llm_model,
        )
    if provider == "gemini":
        gemini_default_url = (
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
        )
        api_url = (
            gemini_default_url
            if settings.llm_api_url == "https://api.openai.com/v1/chat/completions"
            else settings.llm_api_url
        )
        model = (
            "gemini-2.5-flash"
            if settings.llm_model == "gpt-4o-mini"
            else settings.llm_model
        )
        return OpenAICompatibleLLM(
            api_url=api_url,
            api_key=settings.llm_api_key or "",
            model=model,
        )
    if provider == "anthropic":
        return AnthropicLLM(
            api_key=settings.llm_api_key or "",
            model=settings.llm_model,
        )
    raise ExternalDependencyError(f"Unsupported LLM provider: {provider}")
