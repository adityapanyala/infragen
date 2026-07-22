"""Shared Groq client used by every agent.

Single choke point for all LLM traffic so that:
- model availability is validated once against Groq's live /models endpoint
  (Groq deprecates models often; IDs in config are candidates, not guarantees)
- 429 rate limits are retried with exponential backoff in one place
"""

from __future__ import annotations

import json
import random
import time
from typing import Any

import httpx
from groq import Groq, RateLimitError, APIStatusError

from infragen import config

_MAX_RETRIES = 5
_BACKOFF_BASE_SECONDS = 2.0


class NoAvailableModelError(RuntimeError):
    pass


class LLMClient:
    """Wraps groq.Groq with model resolution and retry/backoff."""

    def __init__(self) -> None:
        self._client = Groq(api_key=config.get_groq_api_key())
        available = self._fetch_available_models()
        self.model_main = self._resolve(config.MODEL_MAIN_CANDIDATES, available, "main")
        self.model_fast = self._resolve(config.MODEL_FAST_CANDIDATES, available, "fast")

    def _fetch_available_models(self) -> set[str]:
        resp = httpx.get(
            f"{config.GROQ_API_BASE}/models",
            headers={"Authorization": f"Bearer {config.get_groq_api_key()}"},
            timeout=15,
        )
        resp.raise_for_status()
        return {m["id"] for m in resp.json().get("data", [])}

    @staticmethod
    def _resolve(candidates: list[str], available: set[str], role: str) -> str:
        for model_id in candidates:
            if model_id in available:
                return model_id
        raise NoAvailableModelError(
            f"None of the configured {role} models {candidates} are available on Groq. "
            f"Set INFRAGEN_MODEL_{role.upper()} to one of: {sorted(available)}"
        )

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        fast: bool = False,
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> Any:
        """Run one chat completion; returns the first choice's message object."""
        kwargs: dict[str, Any] = {
            "model": self.model_fast if fast else self.model_main,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        last_error: Exception | None = None
        for attempt in range(_MAX_RETRIES):
            try:
                response = self._client.chat.completions.create(**kwargs)
                return response.choices[0].message
            except RateLimitError as err:
                last_error = err
                delay = _BACKOFF_BASE_SECONDS * (2**attempt) + random.uniform(0, 1)
                time.sleep(delay)
            except APIStatusError as err:
                if err.status_code >= 500:
                    last_error = err
                    time.sleep(_BACKOFF_BASE_SECONDS * (2**attempt))
                else:
                    raise
        raise RuntimeError(f"Groq request failed after {_MAX_RETRIES} retries") from last_error

    def chat_json(self, messages: list[dict[str, Any]], *, fast: bool = False) -> dict[str, Any]:
        """Chat completion that must return a JSON object; parses and returns it."""
        message = self.chat(messages, fast=fast, json_mode=True)
        return json.loads(message.content)


_client: LLMClient | None = None


def get_client() -> LLMClient:
    """Lazily construct the singleton client (import stays side-effect free)."""
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
