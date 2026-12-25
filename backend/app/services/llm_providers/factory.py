"""Builds the provider chain from settings."""

from __future__ import annotations

import logging

import httpx

from app.core.config import Settings
from app.services.llm_providers.base import LLMProvider
from app.services.llm_providers.fallback import FallbackLLM

logger = logging.getLogger(__name__)


def build_llm(settings: Settings, client: httpx.AsyncClient) -> FallbackLLM:
    """The configured providers in ``LLM_PROVIDERS`` order.

    Providers whose API key is missing are skipped (with a warning), so a single
    ``GEMINI_API_KEY`` is enough to get started.
    """
    from app.services.llm_providers.gemini import GeminiProvider
    from app.services.llm_providers.ollama import OllamaProvider
    from app.services.llm_providers.openai import OpenAIProvider

    providers: list[LLMProvider] = []
    for name in settings.llm_providers:
        if name == "gemini":
            if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
                logger.warning("gemini is listed in LLM_PROVIDERS but GEMINI_API_KEY is empty")
                continue
            providers.append(
                GeminiProvider(
                    settings.gemini_api_key.get_secret_value(),
                    settings.gemini_model,
                    client=client,
                    max_retries=settings.llm_max_retries,
                    thinking_budget=settings.gemini_thinking_budget,
                )
            )
        elif name == "openai":
            if settings.openai_api_key is None or not settings.openai_api_key.get_secret_value():
                logger.warning("openai is listed in LLM_PROVIDERS but OPENAI_API_KEY is empty")
                continue
            providers.append(
                OpenAIProvider(
                    settings.openai_api_key.get_secret_value(),
                    settings.openai_model,
                    client=client,
                    base_url=settings.openai_base_url,
                    max_retries=settings.llm_max_retries,
                )
            )
        else:
            providers.append(
                OllamaProvider(
                    settings.ollama_model,
                    client=client,
                    base_url=settings.ollama_base_url,
                    max_retries=settings.llm_max_retries,
                )
            )
    return FallbackLLM(providers)
