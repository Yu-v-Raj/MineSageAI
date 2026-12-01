"""Provider factory. Tests override the provider with `set_llm_provider` (labelled fixture provider)."""

from __future__ import annotations

import threading

from app.core.config import get_settings
from app.llm.base import LLMProvider, LLMUnavailableError, T

_lock = threading.Lock()
_override: LLMProvider | None = None
_cached: LLMProvider | None = None


class UnconfiguredProvider(LLMProvider):
    """Used when no API key is set. Every call fails loudly; nothing is fabricated."""

    name = "unconfigured"

    def __init__(self, reason: str):
        self.reason = reason

    def is_configured(self) -> bool:
        return False

    def generate_structured(self, *, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T:
        raise LLMUnavailableError(self.reason)

    def embed(self, texts: list[str], *, task: str = "document") -> list[list[float]]:
        raise LLMUnavailableError(self.reason)


def set_llm_provider(provider: LLMProvider | None) -> None:
    global _override
    with _lock:
        _override = provider


def get_llm_provider() -> LLMProvider:
    global _cached
    if _override is not None:
        return _override
    with _lock:
        if _cached is None:
            s = get_settings()
            if s.llm_provider == "gemini" and s.gemini_api_key:
                from app.llm.gemini import GeminiProvider

                _cached = GeminiProvider(s.gemini_api_key, s.gemini_model, s.gemini_embedding_model, s.embedding_dimensions,
                                         s.llm_timeout_seconds, fallback_models=s.gemini_fallback_models)
            else:
                _cached = UnconfiguredProvider("No LLM provider configured. Set GEMINI_API_KEY (and LLM_PROVIDER=gemini) in backend/.env.")
        return _cached
