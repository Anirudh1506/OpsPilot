"""LLM providers behind one call: structured output for a step's Pydantic schema, plus usage.

- AnthropicProvider: Claude via the official SDK, structured outputs (`messages.parse`), provider-reported usage.
- HeuristicProvider: a deterministic rule-based reasoner over the same structured context. No network, no key;
  it makes the system, tests and benchmark reproducible. Its token counts are estimates of the prompt it was given.
"""

import json
import os
import time
from typing import Any, Callable

from pydantic import BaseModel

from app.budget import estimate_tokens
from app.observability import log_event


class LLMError(Exception):
    """The call failed or returned nothing usable (API error, refusal, truncation)."""


class LLMResult(BaseModel):
    parsed: Any
    model: str
    input_tokens: int
    output_tokens: int
    usage_source: str  # provider | estimate
    latency_ms: int


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, client=None):
        import anthropic
        # Credentials: ANTHROPIC_API_KEY, or a profile from `ant auth login`. The SDK retries 429/5xx twice.
        self.client = client or anthropic.Anthropic(timeout=120.0, max_retries=2)
        self._errors = (anthropic.APIError,)

    def complete(self, step: str, system: str, user: str, schema: type[BaseModel], model: str, max_tokens: int,
                 effort: str, context: dict) -> LLMResult:
        started = time.perf_counter()
        kwargs: dict = {}
        if not model.startswith("claude-haiku"):
            # Server-side fallback if a safety classifier declines the request (not offered for Haiku).
            kwargs = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        try:
            response = self.client.beta.messages.parse(
                model=model, max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_format=schema, output_config={"effort": effort}, **kwargs)
        except self._errors as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        if response.stop_reason == "refusal":
            raise LLMError("model declined the request (refusal)")
        if response.stop_reason == "max_tokens":
            raise LLMError("output truncated at max_tokens")
        if response.parsed_output is None:
            raise LLMError("no structured output in response")
        u = response.usage
        input_tokens = u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        return LLMResult(parsed=response.parsed_output, model=response.model, input_tokens=input_tokens,
                         output_tokens=u.output_tokens, usage_source="provider",
                         latency_ms=round((time.perf_counter() - started) * 1000))


class HeuristicProvider:
    name = "heuristic"

    def __init__(self, handlers: dict[str, Callable[[dict], BaseModel]]):
        self.handlers = handlers

    def complete(self, step: str, system: str, user: str, schema: type[BaseModel], model: str, max_tokens: int,
                 effort: str, context: dict) -> LLMResult:
        started = time.perf_counter()
        parsed = self.handlers[step](context)
        assert isinstance(parsed, schema)
        return LLMResult(parsed=parsed, model="heuristic-v1", input_tokens=estimate_tokens(system + user),
                         output_tokens=estimate_tokens(parsed.model_dump_json()), usage_source="estimate",
                         latency_ms=round((time.perf_counter() - started) * 1000))


def default_provider_name() -> str:
    """anthropic when OPSPILOT_LLM_PROVIDER says so, or when it is unset and an API key is configured."""
    configured = os.environ.get("OPSPILOT_LLM_PROVIDER", "").lower()
    if configured in ("anthropic", "heuristic"):
        return configured
    return "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "heuristic"


def log_call(step: str, result: LLMResult, prompt_version: str) -> None:
    log_event("llm_call", step=step, model=result.model, prompt_version=prompt_version, input_tokens=result.input_tokens,
              output_tokens=result.output_tokens, usage_source=result.usage_source, latency_ms=result.latency_ms)


def dumps(obj: Any) -> str:
    return json.dumps(obj, default=str, separators=(",", ":"))
