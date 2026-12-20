"""Thin, defensive wrapper around the official `google-genai` SDK.

Design rules:
* The API key is only read from the environment (via Settings) and is scrubbed from error text.
* Any failure raises GeminiError -- callers then use a clearly-labelled rule-based fallback.
* `GeminiSession` is a per-request wrapper with a circuit-breaker so one outage does not cause
  four consecutive timeouts.
"""
from __future__ import annotations

import logging
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

logger = logging.getLogger("trustguard.gemini")

T = TypeVar("T", bound=BaseModel)


class GeminiError(Exception):
    """kind='api' => service problem (circuit breaker trips); kind='invalid_output' => bad/blocked model output."""

    def __init__(self, message: str, kind: str = "api"):
        super().__init__(message)
        self.kind = kind


class GeminiClient:
    def __init__(self, api_key: str | None, model: str, timeout_seconds: float = 25.0):
        self._api_key = api_key
        self.model = model
        self._timeout_ms = int(timeout_seconds * 1000)
        self._client = None
        self._init_error: str | None = None

    @property
    def available(self) -> bool:
        return bool(self._api_key) and self._init_error is None

    @property
    def unavailable_reason(self) -> str | None:
        if not self._api_key:
            return "GEMINI_API_KEY is not configured"
        return self._init_error

    def _ensure_client(self):
        if self._client is not None:
            return self._client
        try:
            from google import genai
            from google.genai import types

            self._client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(timeout=self._timeout_ms),
            )
        except Exception as exc:  # noqa: BLE001
            self._init_error = f"Gemini SDK could not be initialised: {type(exc).__name__}"
            raise GeminiError(self._init_error, kind="api") from None
        return self._client

    def _scrub(self, message: str) -> str:
        if self._api_key:
            message = message.replace(self._api_key, "***")
        return message[:300]

    def generate_json(self, *, system_instruction: str, prompt: str, schema: type[T]) -> T:
        if not self.available:
            raise GeminiError(self.unavailable_reason or "Gemini unavailable", kind="api")
        client = self._ensure_client()
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=0.0,
            max_output_tokens=8192,  # Gemini 3.x thinking tokens count toward this budget
            response_mime_type="application/json",
            response_schema=schema,
        )
        if self.model.startswith("gemini-3"):
            # These extraction/classification tasks are simple: low thinking = faster and cheaper.
            config.thinking_config = types.ThinkingConfig(thinking_level="low")
        last_error = "unknown error"
        for attempt in range(2):
            try:
                response = client.models.generate_content(model=self.model, contents=prompt, config=config)
                text = (response.text or "").strip()
            except Exception as exc:  # noqa: BLE001 - SDK raises many error types
                last_error = f"{type(exc).__name__}: {self._scrub(str(exc))}"
                logger.warning("Gemini API call failed (attempt %d): %s", attempt + 1, last_error)
                time.sleep(0.4 * (attempt + 1))
                continue
            if not text:
                raise GeminiError("Gemini returned an empty / blocked response", kind="invalid_output")
            if text.startswith("```"):
                text = text.strip("`")
                text = text[4:] if text.lower().startswith("json") else text
            try:
                return schema.model_validate_json(text.strip())
            except ValidationError:
                raise GeminiError("Gemini output did not match the required schema", kind="invalid_output") from None
        raise GeminiError(last_error, kind="api")


class GeminiSession:
    """Per-analysis wrapper: remembers whether Gemini is usable so agents fail fast and honestly."""

    def __init__(self, client: GeminiClient | None):
        self._client = client
        self.model: str | None = getattr(client, "model", None)
        self.disabled_reason: str | None = None
        if client is None or not client.available:
            self.disabled_reason = (getattr(client, "unavailable_reason", None) or "Gemini client not configured")

    @property
    def available(self) -> bool:
        return self.disabled_reason is None

    def generate_json(self, *, system_instruction: str, prompt: str, schema: type[T]) -> T:
        if not self.available:
            raise GeminiError(self.disabled_reason or "Gemini unavailable", kind="api")
        try:
            return self._client.generate_json(system_instruction=system_instruction, prompt=prompt, schema=schema)
        except GeminiError as exc:
            if exc.kind == "api":
                self.disabled_reason = f"Skipped after earlier Gemini API failure ({exc})"
            raise
