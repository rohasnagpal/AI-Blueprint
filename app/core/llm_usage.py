from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator


_active_usage: ContextVar[list[dict[str, Any]] | None] = ContextVar("active_llm_usage", default=None)


@contextmanager
def collect_llm_usage() -> Iterator[list[dict[str, Any]]]:
    entries: list[dict[str, Any]] = []
    token = _active_usage.set(entries)
    try:
        yield entries
    finally:
        _active_usage.reset(token)


def record_llm_usage(entry: dict[str, Any]) -> None:
    entries = _active_usage.get()
    if entries is None:
        return
    entries.append(_clean(entry))


def summarize_llm_usage(entries: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "calls": len(entries),
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "cost": 0.0,
        "currency": "USD",
        "cost_unit": "usd",
        "cost_label": "USD",
        "has_cost": False,
        "models": [],
        "providers": [],
        "entries": entries,
    }
    models: list[str] = []
    providers: list[str] = []
    for entry in entries:
        usage = entry.get("usage") if isinstance(entry.get("usage"), dict) else {}
        provider = str(entry.get("provider") or "").strip()
        prompt_tokens = _int(usage.get("prompt_tokens") if usage.get("prompt_tokens") is not None else usage.get("input_tokens"))
        completion_tokens = _int(usage.get("completion_tokens") if usage.get("completion_tokens") is not None else usage.get("output_tokens"))
        total_tokens = _int(usage.get("total_tokens")) or prompt_tokens + completion_tokens
        summary["prompt_tokens"] += prompt_tokens
        summary["completion_tokens"] += completion_tokens
        summary["total_tokens"] += total_tokens
        cost = _float(usage.get("cost"))
        if cost is not None:
            summary["cost"] += cost
            summary["has_cost"] = True
            cost_unit = str(usage.get("cost_unit") or "usd").strip()
            if summary["cost_unit"] != cost_unit:
                summary["cost_unit"] = "mixed"
                summary["currency"] = "MIXED"
                summary["cost_label"] = "mixed units"
        model = str(entry.get("resolved_model") or entry.get("requested_model") or "").strip()
        if provider and provider not in providers:
            providers.append(provider)
        if model and model not in models:
            models.append(model)
    summary["models"] = models
    summary["providers"] = providers
    summary["cost"] = round(float(summary["cost"]), 8)
    return summary


def _clean(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
