"""Correlation IDs, structured JSON logging, per-task LLM context, and token/cost accounting."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

# Approximate USD per 1M tokens (input, output) for cost tracking and budget caps.
# Free-tier / unpriced models fall back to a conservative default estimate.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-3.1-flash-lite": (0.075, 0.30),
    "openai/gpt-oss-20b": (0.10, 0.30),
    "llama-3.3-70b-versatile": (0.59, 0.79),
}
DEFAULT_PRICING_PER_1M: tuple[float, float] = (0.20, 0.60)


class TaskBudgetExceededError(RuntimeError):
    """Raised when a mission exceeds its configured USD token cost budget."""


@dataclass
class TaskCostLedger:
    """Tracks token consumption, estimated cost, and phase latencies for one task."""

    task_id: str
    max_cost_usd: float | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0
    estimated_cost_usd: float = 0.0
    by_model: dict[str, dict[str, float | int]] = field(default_factory=dict)
    phase_timings_ms: dict[str, float] = field(default_factory=dict)

    def record_usage(
        self,
        *,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int | None = None,
    ) -> None:
        in_tok = max(0, int(prompt_tokens or 0))
        out_tok = max(0, int(completion_tokens or 0))
        tot_tok = max(in_tok + out_tok, int(total_tokens or 0))
        in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, DEFAULT_PRICING_PER_1M)
        call_cost = (in_tok * in_rate + out_tok * out_rate) / 1_000_000.0

        self.prompt_tokens += in_tok
        self.completion_tokens += out_tok
        self.total_tokens += tot_tok
        self.llm_calls += 1
        self.estimated_cost_usd += call_cost

        key = f"{provider}:{model}"
        bucket = self.by_model.setdefault(
            key,
            {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0},
        )
        bucket["calls"] = int(bucket["calls"]) + 1
        bucket["prompt_tokens"] = int(bucket["prompt_tokens"]) + in_tok
        bucket["completion_tokens"] = int(bucket["completion_tokens"]) + out_tok
        bucket["cost_usd"] = round(float(bucket["cost_usd"]) + call_cost, 6)

        if self.max_cost_usd is not None and self.max_cost_usd > 0:
            if self.estimated_cost_usd > self.max_cost_usd:
                raise TaskBudgetExceededError(
                    f"Task '{self.task_id}' exceeded cost budget "
                    f"(${self.estimated_cost_usd:.5f} > ${self.max_cost_usd:.5f})."
                )

    def add_phase_timing(self, phase: str, duration_ms: float) -> None:
        self.phase_timings_ms[phase] = round(
            self.phase_timings_ms.get(phase, 0.0) + max(0.0, duration_ms), 2
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "llm_calls": self.llm_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            "max_cost_usd": self.max_cost_usd,
            "by_model": self.by_model,
            "phase_timings_ms": self.phase_timings_ms,
        }


# Context variables for async-safe per-request / per-task isolation
_request_id_var: ContextVar[str | None] = ContextVar("browsex_request_id", default=None)
_task_id_var: ContextVar[str | None] = ContextVar("browsex_task_id", default=None)
_llm_provider_var: ContextVar[Literal["groq", "gemini"] | None] = ContextVar(
    "browsex_llm_provider", default=None
)
_llm_model_var: ContextVar[str | None] = ContextVar("browsex_llm_model", default=None)
_cost_ledger_var: ContextVar[TaskCostLedger | None] = ContextVar(
    "browsex_cost_ledger", default=None
)


def get_request_id() -> str | None:
    return _request_id_var.get()


def get_task_id() -> str | None:
    return _task_id_var.get()


def get_task_llm_override() -> tuple[Literal["groq", "gemini"] | None, str | None]:
    return _llm_provider_var.get(), _llm_model_var.get()


def get_current_cost_ledger() -> TaskCostLedger | None:
    return _cost_ledger_var.get()


def record_llm_usage(
    *,
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int | None = None,
) -> None:
    """Record LLM token usage on the active task's cost ledger if one is bound."""
    ledger = _cost_ledger_var.get()
    if ledger is not None:
        ledger.record_usage(
            provider=provider,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )


def record_gemini_response_usage(response: Any, model: str) -> None:
    """Safely extract usage_metadata from a google-genai response object."""
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return
    prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
    completion_tokens = getattr(usage, "candidates_token_count", 0) or 0
    total_tokens = getattr(usage, "total_token_count", None)
    record_llm_usage(
        provider="gemini",
        model=model,
        prompt_tokens=int(prompt_tokens),
        completion_tokens=int(completion_tokens),
        total_tokens=int(total_tokens) if total_tokens is not None else None,
    )


def record_phase_timing(phase: str, duration_ms: float) -> None:
    ledger = _cost_ledger_var.get()
    if ledger is not None:
        ledger.add_phase_timing(phase, duration_ms)


@contextmanager
def request_correlation_context(request_id: str) -> Iterator[None]:
    token = _request_id_var.set(request_id)
    try:
        yield
    finally:
        _request_id_var.reset(token)


@contextmanager
def task_execution_context(
    *,
    task_id: str,
    provider: Literal["groq", "gemini"] | None = None,
    model: str | None = None,
    ledger: TaskCostLedger | None = None,
) -> Iterator[None]:
    """Bind per-task correlation ID, LLM provider/model override, and cost ledger."""
    t_tok = _task_id_var.set(task_id)
    p_tok = _llm_provider_var.set(provider)
    m_tok = _llm_model_var.set(model)
    l_tok = _cost_ledger_var.set(ledger)
    try:
        yield
    finally:
        _cost_ledger_var.reset(l_tok)
        _llm_model_var.reset(m_tok)
        _llm_provider_var.reset(p_tok)
        _task_id_var.reset(t_tok)


@contextmanager
def measure_phase(phase: str) -> Iterator[None]:
    start = time.monotonic()
    try:
        yield
    finally:
        record_phase_timing(phase, (time.monotonic() - start) * 1000.0)


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter embedding request_id and task_id correlation fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        req_id = _request_id_var.get()
        task_id = _task_id_var.get()
        if req_id:
            payload["request_id"] = req_id
        if task_id:
            payload["task_id"] = task_id
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_structured_logging(log_format: str = "json") -> None:
    """Configure root logger formatter cleanly without duplicating handlers."""
    if log_format.lower() != "json":
        return
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root.addHandler(handler)
        root.setLevel(logging.INFO)
        return
    for handler in root.handlers:
        handler.setFormatter(JsonLogFormatter())
