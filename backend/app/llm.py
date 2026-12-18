"""OpenAI-compatible provider layer.

Config comes from the unprefixed env LLM_BASE_URL / LLM_MODEL / LLM_API_KEY. The key
is server-side only and is never returned, logged, or placed in any message. The
provider is asked for strict JSON {sql, clarification, explanation}; any failure is
surfaced as a plain message with no stack trace. (Exact limit text + caching: P3b.)
"""

import json

import httpx

from .prompts import SYSTEM_PROMPT, build_user_message
from .settings import settings

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "sql": {"type": ["string", "null"]},
        "clarification": {"type": ["string", "null"]},
        "choices": {"type": ["array", "null"], "items": {"type": "string"}, "maxItems": 3},
        "explanation": {"type": "string"},
    },
    "required": ["sql", "clarification", "choices", "explanation"],
}

NOT_CONFIGURED_MESSAGE = "AI provider not configured"
LIMIT_MESSAGE = "AI provider limit reached. Saved answers still work. Try again later."


class ProviderError(RuntimeError):
    """Raised with a plain, stack-free message when the provider fails."""


class ProviderLimitError(ProviderError):
    """Raised on a rate-limit / quota / credit error (HTTP 429/402 or a quota body).
    Subclasses ProviderError so existing handlers still catch it; the workflow handles
    it first to show the limit message and make no retry."""


def _is_limit(status: int, body_lower: str) -> bool:
    if status in (429, 402):
        return True
    return any(w in body_lower for w in
               ("insufficient_quota", "quota", "rate limit", "rate_limit", "credit", "billing"))


def configured() -> bool:
    return bool(settings.llm_base_url and settings.llm_model and settings.llm_api_key)


_CURRENCY_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {"currency": {"type": ["string", "null"]}},
    "required": ["currency"],
}


def parse_currency(text: str, supported: list[str]) -> str | None:
    """CURRENCY-1: does `text` ask to change the display currency, and to which of
    `supported`? Returns a currency code or None (not a currency request, or the
    provider isn't configured/failed -- callers already gate this behind a cheap
    keyword check, so a failure here just means "not recognised", never an error)."""
    if not configured():
        return None
    prompt = (
        "The user may be asking to change which currency money amounts are shown in. "
        f"Supported currency codes: {', '.join(supported)}. "
        "Reply with JSON {\"currency\": <one of those codes, or null if this is not a "
        "request to change the display currency>}."
    )
    body = {
        "model": settings.llm_model, "temperature": 0,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "currency", "schema": _CURRENCY_SCHEMA, "strict": True},
        },
    }
    try:
        resp = httpx.post(
            settings.llm_base_url.rstrip("/") + "/chat/completions", json=body,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"}, timeout=15.0,
        )
        if resp.status_code != 200:
            return None
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
        code = data.get("currency")
        return code if code in supported else None
    except Exception:
        return None


def plan(question: str, columns: list[dict], row_count: int, retrieved_docs: list[dict],
         thread: list[dict] | None = None, clarification_choice: str | None = None) -> dict:
    """Ask the provider for a plan. Returns {sql, clarification, choices, explanation}.
    Exactly one HTTP call; a limit error raises ProviderLimitError (no retry here)."""
    if not configured():
        raise ProviderError(NOT_CONFIGURED_MESSAGE)
    user = build_user_message(question, columns, row_count, retrieved_docs, thread, clarification_choice)
    body = {
        "model": settings.llm_model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "plan", "schema": PLAN_SCHEMA, "strict": True},
        },
    }
    url = settings.llm_base_url.rstrip("/") + "/chat/completions"
    try:
        resp = httpx.post(
            url, json=body,
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            timeout=30.0,
        )
    except Exception:
        # Never leak the request (it carries the key) or a stack trace.
        raise ProviderError("The AI provider could not be reached or returned an unexpected response.")

    if resp.status_code != 200:
        if _is_limit(resp.status_code, resp.text.lower()):
            raise ProviderLimitError(LIMIT_MESSAGE)
        raise ProviderError("The AI provider could not be reached or returned an unexpected response.")

    try:
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
    except Exception:
        raise ProviderError("The AI provider returned an unexpected response.")
    if not isinstance(data, dict) or "explanation" not in data:
        raise ProviderError("The AI provider returned an unexpected response.")

    choices = data.get("choices")
    choices = [str(x) for x in choices][:3] if isinstance(choices, list) else None
    return {
        "sql": data.get("sql"),
        "clarification": data.get("clarification"),
        "choices": choices,
        "explanation": data.get("explanation", ""),
    }
