"""Gemini implementation of the LLM provider abstraction (google-genai SDK)."""

from __future__ import annotations

import logging

from pydantic import ValidationError

from app.llm.base import LLMError, LLMProvider, LLMTransientError, T

log = logging.getLogger(__name__)

_TRANSIENT_CODES = {408, 429, 500, 502, 503, 504}


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, embedding_model: str, embedding_dimensions: int = 768, timeout_s: int = 120,
                 fallback_models: list[str] | None = None):
        from google import genai
        from google.genai import types

        self._types = types
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=timeout_s * 1000))
        self.model = model
        self.models = [model, *[m for m in (fallback_models or []) if m != model]]
        self.embedding_model = embedding_model
        self.embedding_dimensions = embedding_dimensions

    def _call(self, fn, *args, **kwargs):
        from google.genai import errors

        try:
            return fn(*args, **kwargs)
        except errors.APIError as exc:
            code = getattr(exc, "code", None)
            if code in _TRANSIENT_CODES:
                raise LLMTransientError(f"Gemini transient error {code}: {exc}") from exc
            raise LLMError(f"Gemini error {code}: {exc}") from exc
        except (TimeoutError, ConnectionError) as exc:
            raise LLMTransientError(f"Gemini connection error: {exc}") from exc
        except Exception as exc:  # httpx timeouts etc.
            if "timeout" in type(exc).__name__.lower():
                raise LLMTransientError(f"Gemini timeout: {exc}") from exc
            raise

    def generate_structured(self, *, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T:
        """Try the primary model, then each fallback model when one is overloaded or rate-limited."""
        last: LLMTransientError | None = None
        for model in self.models:
            try:
                return self._generate(model, system=system, prompt=prompt, schema=schema, temperature=temperature)
            except LLMTransientError as exc:
                last = exc
                log.warning("Gemini model %s unavailable (%s); trying next model", model, str(exc)[:120])
        assert last is not None
        raise last

    def _generate(self, model: str, *, system: str, prompt: str, schema: type[T], temperature: float) -> T:
        t = self._types
        contents = prompt
        last_error: str | None = None
        for attempt in range(2):  # one repair attempt on invalid JSON
            if last_error:
                contents = (
                    f"{prompt}\n\nYour previous response did not match the required JSON schema. "
                    f"Validation error: {last_error[:1500]}\nReturn corrected JSON only."
                )
            resp = self._call(
                self._client.models.generate_content,
                model=model,
                contents=contents,
                config=t.GenerateContentConfig(
                    system_instruction=system,
                    temperature=temperature,
                    response_mime_type="application/json",
                    response_json_schema=schema.model_json_schema(),
                ),
            )
            text = resp.text or ""
            try:
                return schema.model_validate_json(text)
            except ValidationError as exc:
                last_error = str(exc)
                log.warning("Gemini output failed validation (attempt %s): %s", attempt + 1, last_error[:300])
        raise LLMError(f"Gemini output failed schema validation for {schema.__name__}: {last_error}")

    def embed(self, texts: list[str], *, task: str = "document") -> list[list[float]]:
        t = self._types
        out: list[list[float]] = []
        task_type = "RETRIEVAL_QUERY" if task == "query" else "RETRIEVAL_DOCUMENT"
        for i in range(0, len(texts), 64):
            batch = texts[i : i + 64]
            resp = self._call(
                self._client.models.embed_content,
                model=self.embedding_model,
                contents=batch,
                config=t.EmbedContentConfig(output_dimensionality=self.embedding_dimensions, task_type=task_type),
            )
            out.extend(list(e.values) for e in resp.embeddings)
        return out
