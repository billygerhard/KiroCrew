"""``turn_usage``: a harnesses.json descriptor declares where its turns report usage.

The replayed frames are a live Grok Build 1.0.96 capture
(``test/fixtures/operator_harness_frames/grok/turn-usage-live.jsonl``): the
``session/prompt`` result carries the turn's ``_meta.usage``.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest
from acp_runtime_helpers import _fast_no_report_ceiling  # noqa: F401
from acp_runtime_helpers import _pinned_kiro_cli_version  # noqa: F401
from acp_runtime_helpers import _make_runtime, _register

from kiro_crew.acp.declared_turn_usage import (
    TURN_USAGE_META_USAGE,
    parse_declared_turn_usage,
    parse_meta_usage,
)
from kiro_crew.acp.harness import _reset_operator_register
from kiro_crew.acp.harness.descriptor import (
    HarnessDescriptor,
    descriptor_from_mapping,
    validate_descriptor,
)
from kiro_crew.acp.harness.operator_registry import (
    _reset_operator_diagnostics,
    load_and_register_operator_descriptors,
)
from kiro_crew.acp.runtime import AcpSessionHandle
from kiro_crew.acp.types import TurnUsage
from kiro_crew.agent_sdk import backend_install
from kiro_crew.agent_sdk.backends import ACP_BACKENDS_REPORT_USAGE
from kiro_crew.agent_sdk.operator_backend_registry import _reset_registered_backends

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "operator_harness_frames"
    / "grok"
    / "turn-usage-live.jsonl"
)


def _frames() -> tuple[dict, list[dict]]:
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    return json.loads(lines[0])["_meta"], [json.loads(line) for line in lines[1:] if line]


def _prompt_result() -> dict:
    meta, frames = _frames()
    assert meta["recorded"] == "live"
    return next(f["result"] for f in frames if "result" in f)


# ── validation ─────────────────────────────────────────────────────────────


def _grok(**overrides) -> HarnessDescriptor:
    fields = dict(
        id="grok",
        executable="/opt/grok/bin/grok",
        argv=("{executable}", "agent", "stdio"),
        routing="native_ask",
        min_sandbox="standard",
    )
    fields.update(overrides)
    return HarnessDescriptor(**fields)


def test_a_known_turn_usage_shape_is_valid():
    assert validate_descriptor(_grok(turn_usage=TURN_USAGE_META_USAGE), taken_ids=()) == []
    assert validate_descriptor(_grok(), taken_ids=()) == []


def test_an_unknown_turn_usage_shape_is_refused():
    reasons = validate_descriptor(_grok(turn_usage="metausage"), taken_ids=())
    assert any(r.startswith("turn_usage is not one of: meta_usage") for r in reasons), reasons


def test_a_non_string_turn_usage_is_refused_at_parse():
    raw = {
        "executable": "/opt/grok/bin/grok",
        "argv": ["{executable}", "agent", "stdio"],
        "turn_usage": True,
    }
    descriptor, reasons = descriptor_from_mapping(raw, harness_id="grok")
    assert descriptor is None
    assert any("turn_usage must be a string" in r for r in reasons), reasons


def test_turn_usage_parses_onto_the_descriptor():
    raw = {
        "executable": "/opt/grok/bin/grok",
        "argv": ["{executable}", "agent", "stdio"],
        "turn_usage": "meta_usage",
    }
    descriptor, reasons = descriptor_from_mapping(raw, harness_id="grok")
    assert reasons == []
    assert descriptor is not None and descriptor.turn_usage == TURN_USAGE_META_USAGE


# ── the shape ──────────────────────────────────────────────────────────────


def test_the_recorded_result_reads_as_disjoint_counts_and_usd():
    usage = parse_meta_usage(_prompt_result())
    assert usage is not None
    # inputTokens 34771 holds the 18816 cached reads.
    assert usage.input_tokens == 34771 - 18816
    assert usage.cache_read_tokens == 18816
    assert usage.cache_write_tokens == 0
    assert usage.output_tokens == 137
    assert usage.model_calls == 2
    assert usage.cost_usd == pytest.approx(421400000 * 1e-10)


@pytest.mark.parametrize(
    "result",
    [
        None,
        {"stopReason": "end_turn"},
        {"stopReason": "end_turn", "_meta": {"usage": "x"}},
        {"stopReason": "end_turn", "_meta": []},
    ],
)
def test_a_result_without_meta_usage_reads_none(result):
    assert parse_meta_usage(result) is None


def test_malformed_counts_read_as_zero_and_never_raise():
    usage = parse_meta_usage(
        {
            "_meta": {
                "usage": {
                    "inputTokens": float("nan"),
                    "outputTokens": True,
                    "cachedReadTokens": "9",
                    "costUsdTicks": -5,
                    "modelCalls": float("inf"),
                }
            }
        }
    )
    assert usage is not None
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (0, 0, 0)
    assert (usage.cost_usd, usage.model_calls) == (0.0, 0)


def test_an_undeclared_backend_reads_none():
    assert parse_declared_turn_usage("grok-not-registered", _prompt_result()) is None


# ── registration and replay ───────────────────────────────────────────────


@pytest.fixture
def registered(tmp_path):
    wrapper = tmp_path / "grok"
    wrapper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    base = {
        "executable": str(wrapper),
        "argv": ["{executable}", "agent", "stdio"],
        "mcp_delivery": "session_array",
        "routing": "native_ask",
        "min_sandbox": "standard",
    }
    entries = {
        "grok": dict(base, display_name="Grok Build", turn_usage="meta_usage"),
        "grok-plain": dict(base, display_name="Grok Plain"),
    }
    harnesses = tmp_path / "harnesses.json"
    harnesses.write_text(json.dumps(entries), encoding="utf-8")
    backend_install.clear_probe_cache()
    ids = load_and_register_operator_descriptors(path=harnesses)
    yield ids
    _reset_registered_backends()
    _reset_operator_register()
    _reset_operator_diagnostics()
    backend_install.clear_probe_cache()


def _handle(backend: str) -> AcpSessionHandle:
    rt, _, _proc = _make_runtime()
    rt._acp_backend = backend
    queues = _register(rt, "grok-session-1")
    return AcpSessionHandle("grok-session-1", queues["grok-session-1"], rt)


def test_declaring_turn_usage_records_the_backend_as_reporting_usage(registered):
    assert {"grok", "grok-plain"} <= set(registered)
    assert "grok" in ACP_BACKENDS_REPORT_USAGE
    assert "grok-plain" not in ACP_BACKENDS_REPORT_USAGE


@pytest.mark.asyncio
async def test_a_recorded_grok_result_lands_tokens_and_cost_on_the_turn(registered):
    handle = _handle("grok")
    handle._track_prompt_usage(_prompt_result())
    usage = handle.last_prompt_stats.to_turn_usage()
    assert usage.input_tokens == 15955
    assert usage.output_tokens == 137
    assert usage.cache_read_tokens == 18816
    assert usage.cache_creation_tokens == 0
    assert usage.cost_usd == pytest.approx(0.04214)
    assert usage.num_turns == 2


@pytest.mark.asyncio
async def test_a_descriptor_without_turn_usage_is_unchanged(registered):
    handle = _handle("grok-plain")
    handle._track_prompt_usage(_prompt_result())
    assert handle.last_prompt_stats.to_turn_usage() == TurnUsage()
