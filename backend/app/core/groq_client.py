"""Emergency Groq OpenAI-compatible JSON fallback client for BrowseX."""

import asyncio
import json
import logging
from typing import TypeVar

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.redaction import redact_secrets
from app.core.telemetry import record_llm_usage

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


def is_gemini_fallback_trigger(exc: Exception | None) -> bool:
    """Return True if an exception indicates Gemini rate-limit, quota, or timeout."""
    if exc is None:
        return False
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return True
    err_name = type(exc).__name__.lower()
    if any(k in err_name for k in ("ratelimit", "timeout", "quota", "unavailable")):
        return True
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (429, 503, 504):
        return True
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "429",
            "quota",
            "rate limit",
            "rate_limit",
            "resource_exhausted",
            "exceeded your current quota",
            "free_tier",
            "timeout",
            "timed out",
            "too many requests",
            "temporarily unavailable",
        )
    )


async def call_groq_json(
    *,
    system_instruction: str,
    user_prompt: str,
    schema_cls: type[T],
    temperature: float = 0.1,
) -> tuple[T, str]:
    """Call Groq chat completions with JSON mode and validate against schema_cls.

    Returns (validated_model, model_used).
    """
    if not settings.is_groq_configured or not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    schema_json = json.dumps(schema_cls.model_json_schema(), separators=(",", ":"))
    full_user_prompt = (
        f"{user_prompt}\n\n"
        "Respond with a single valid JSON object strictly matching this JSON Schema "
        "(no markdown fences, no commentary):\n"
        f"{schema_json}"
    )

    headers = {
        "Authorization": f"Bearer {settings.groq_api_key.strip()}",
        "Content-Type": "application/json",
    }

    active_groq_model = settings.active_model if settings.active_provider == "groq" else settings.groq_model
    candidate_models = [active_groq_model]
    if active_groq_model != "llama-3.3-70b-versatile":
        candidate_models.append("llama-3.3-70b-versatile")

    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=settings.groq_timeout_seconds) as client:
        for model_name in candidate_models:
            payload = {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": full_user_prompt},
                ],
                "response_format": {"type": "json_object"},
                "temperature": temperature,
            }
            try:
                resp = await client.post(
                    GROQ_CHAT_COMPLETIONS_URL,
                    headers=headers,
                    json=payload,
                )
                if resp.status_code == 400 and model_name != candidate_models[-1]:
                    logger.warning(
                        "Groq model %s returned 400 for json_object; trying fallback model.",
                        model_name,
                    )
                    continue
                resp.raise_for_status()
                data = resp.json()
                usage = data.get("usage") or {}
                if usage:
                    record_llm_usage(
                        provider="groq",
                        model=model_name,
                        prompt_tokens=int(usage.get("prompt_tokens") or 0),
                        completion_tokens=int(usage.get("completion_tokens") or 0),
                        total_tokens=int(usage.get("total_tokens") or 0),
                    )
                raw_content = data["choices"][0]["message"]["content"]
                validated = schema_cls.model_validate_json(raw_content)
                return validated, model_name
            except Exception as exc:
                last_err = exc
                safe_msg = str(redact_secrets(str(exc)))
                logger.warning("Groq fallback call failed on model %s: %s", model_name, safe_msg)

    raise RuntimeError(f"Groq fallback failed: {redact_secrets(str(last_err))}")
