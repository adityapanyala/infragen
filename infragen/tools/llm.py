"""Shared ChatGroq factory used by every agent / graph node.

Single choke point for all LLM construction so that:
- model availability is validated once against Groq's live /models endpoint
  (Groq deprecates models often; IDs in config are candidates, not guarantees)
- retry behavior for rate limits is configured in one place

Agents get LangChain chat models from here and use standard LangChain
interfaces (.invoke, .with_structured_output, .bind_tools) on top.
"""

from __future__ import annotations

from functools import lru_cache

import httpx
from langchain_groq import ChatGroq

from infragen import config

_MAX_RETRIES = 5


class NoAvailableModelError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _available_models() -> frozenset[str]:
    resp = httpx.get(
        f"{config.GROQ_API_BASE}/models",
        headers={"Authorization": f"Bearer {config.get_groq_api_key()}"},
        timeout=15,
    )
    resp.raise_for_status()
    return frozenset(m["id"] for m in resp.json().get("data", []))


def _resolve(candidates: list[str], role: str) -> str:
    available = _available_models()
    for model_id in candidates:
        if model_id in available:
            return model_id
    raise NoAvailableModelError(
        f"None of the configured {role} models {candidates} are available on Groq. "
        f"Set INFRAGEN_MODEL_{role.upper()} to one of: {sorted(available)}"
    )


@lru_cache(maxsize=4)
def get_llm(*, fast: bool = False, temperature: float = 0.2, json_mode: bool = False) -> ChatGroq:
    """Return a cached ChatGroq instance for the requested role.

    fast=True → the lightweight model (explainer/docs); otherwise the main
    reasoning model (orchestration, Terraform generation).
    """
    if fast:
        model_id = _resolve(config.MODEL_FAST_CANDIDATES, "fast")
    else:
        model_id = _resolve(config.MODEL_MAIN_CANDIDATES, "main")

    kwargs: dict = {
        "model": model_id,
        "api_key": config.get_groq_api_key(),
        "temperature": temperature,
        "max_retries": _MAX_RETRIES,
    }
    if json_mode:
        kwargs["model_kwargs"] = {"response_format": {"type": "json_object"}}
    return ChatGroq(**kwargs)
