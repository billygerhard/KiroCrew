"""Turn usage a ``harnesses.json`` descriptor declares its harness reports.

A builtin harness's per-turn token counts are read by ``parse_prompt_token_usage``
from the flat (or ``usage``-nested) keys claude-agent-acp writes on the
``session/prompt`` result. An operator harness that reports usage in another shape
declares it in its descriptor's ``turn_usage`` field, and this module reads that
shape. The shape is named for where the numbers sit and how they count, never for
a vendor, so the descriptor path stays config-only: a harness whose result matches
a known shape joins by declaring it; one that does not keeps reporting nothing.

``meta_usage`` (measured on Grok Build 1.0.96, ``grok agent stdio``) is the
result's ``_meta.usage`` object, turn-scoped:

- ``inputTokens`` INCLUDES the cached reads (OpenAI-style counting); the stats keep
  the four counts disjoint, as claude-agent-acp sends them, so the cached reads and
  writes are taken back out of it. Five recorded turns fit list prices exactly
  ($2 / $0.50 / $6 per million uncached / cached / output) only under this reading;
- ``outputTokens``, ``cachedReadTokens``, ``cacheCreationTokens``;
- ``modelCalls``: the model calls the turn made;
- ``costUsdTicks``: the turn's cost in units of 1e-10 USD (a one-word reply was
  248800000 ticks, $0.02488).

Every value comes straight from the harness, so a malformed one reads as absent
and nothing here raises.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from kiro_crew.acp.harness.descriptor import TURN_USAGE_META_USAGE, TURN_USAGE_SHAPES

#: USD per ``costUsdTicks`` unit.
USD_PER_COST_TICK = 1e-10


@dataclass(frozen=True)
class DeclaredTurnUsage:
    """One turn's usage read from a declared shape; counts are disjoint."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    model_calls: int = 0


def _count(raw: Any) -> int:
    """A non-negative finite count, or 0 for anything else (bool included)."""
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return 0
    if isinstance(raw, float) and not math.isfinite(raw):
        return 0
    return int(raw) if raw > 0 else 0


def parse_meta_usage(result: Any) -> DeclaredTurnUsage | None:
    """Read a ``session/prompt`` result's ``_meta.usage``, or None when it has none."""
    if not isinstance(result, dict):
        return None
    meta = result.get("_meta")
    usage = meta.get("usage") if isinstance(meta, dict) else None
    if not isinstance(usage, dict):
        return None
    cache_read = _count(usage.get("cachedReadTokens"))
    cache_write = _count(usage.get("cacheCreationTokens"))
    total_input = _count(usage.get("inputTokens"))
    return DeclaredTurnUsage(
        input_tokens=max(total_input - cache_read - cache_write, 0),
        output_tokens=_count(usage.get("outputTokens")),
        cache_read_tokens=cache_read,
        cache_write_tokens=cache_write,
        cost_usd=_count(usage.get("costUsdTicks")) * USD_PER_COST_TICK,
        model_calls=_count(usage.get("modelCalls")),
    )


def declared_turn_usage_shape(backend: str) -> str:
    """The ``turn_usage`` shape *backend*'s registered descriptor declares, or ``""``."""
    from kiro_crew.acp.harness import operator_descriptor

    descriptor = operator_descriptor(backend) if backend else None
    return descriptor.turn_usage if descriptor is not None else ""


def parse_declared_turn_usage(backend: str, result: Any) -> DeclaredTurnUsage | None:
    """*result*'s usage in the shape *backend* declares; None when it declares none."""
    if declared_turn_usage_shape(backend) == TURN_USAGE_META_USAGE:
        return parse_meta_usage(result)
    return None


__all__ = [
    "TURN_USAGE_META_USAGE",
    "TURN_USAGE_SHAPES",
    "USD_PER_COST_TICK",
    "DeclaredTurnUsage",
    "declared_turn_usage_shape",
    "parse_declared_turn_usage",
    "parse_meta_usage",
]
