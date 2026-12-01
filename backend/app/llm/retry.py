from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from app.core.config import get_settings
from app.core.logging import get_logger
from app.llm.base import LLMTransientError

R = TypeVar("R")
log = get_logger(__name__)


def call_with_retry(fn: Callable[[], R], *, attempts: int | None = None, base_delay: float = 3.0,
                    on_retry: Callable[[int, Exception], None] | None = None) -> R:
    """Retry transient LLM failures with exponential backoff (3s, 6s, 12s ...). Other errors propagate immediately."""
    attempts = attempts or get_settings().llm_max_attempts
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except LLMTransientError as exc:
            if attempt == attempts:
                raise
            delay = base_delay * (2 ** (attempt - 1))
            log.warning("Transient LLM error (attempt %s/%s), retrying in %.1fs: %s", attempt, attempts, delay, exc)
            if on_retry:
                on_retry(attempt, exc)
            time.sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover
