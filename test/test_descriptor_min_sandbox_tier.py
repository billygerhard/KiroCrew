"""A descriptor's ``min_sandbox`` is part of the tier every pre-session check reads.

``_resolve_spawn_plan`` raises a ``harnesses.json`` harness's child to its declared
``min_sandbox``, so with ``agent.sandbox: "off"`` the child still gets its credential
mask. The surfaces that judge a harness before a session (first-run setup's
``sandbox_blocked_backends``, the Agent Harness row, the ``agent.acp_backend`` PATCH,
a crewmate pin) and the factory that picks a session's tier read
``tool_gate.harness_sandbox_mode``, so that one resolution must apply the same floor,
or they refuse a harness the spawn would have masked.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from kiro_prerequisite_helpers import _no_audit

from kiro_crew import kiro_prerequisite as prerequisite_module
from kiro_crew import platform_compat
from kiro_crew.acp import launch as launch_mod
from kiro_crew.acp.harness import _reset_operator_register
from kiro_crew.acp.harness.operator_registry import (
    _reset_operator_diagnostics,
    load_and_register_operator_descriptors,
)
from kiro_crew.agent_sdk import backend_install
from kiro_crew.agent_sdk import tool_gate as gate
from kiro_crew.agent_sdk.operator_backend_registry import (
    _reset_registered_backends,
    registered_min_sandbox,
)
from kiro_crew.config.loader import KiroCrewConfig
from kiro_crew.kiro_prerequisite import KiroPrerequisiteService

_NATIVE_ASK = "grok-floor"
_OWN_FLOOR = "agy-floor"
_OWN_NO_FLOOR = "agy-nofloor"
_SEAT = "seat-clone"


def _session_config(harness_id: str, wrapper: str, **extra: object) -> dict:
    return {
        "id": harness_id,
        "display_name": harness_id.title(),
        "executable": wrapper,
        "argv": ["{executable}"],
        "model_source": "acp_advertised",
        "mcp_delivery": "session_array",
        "routing": "session_config",
        "permission_config": {"option": "mode", "value": "default"},
        **extra,
    }


@pytest.fixture
def registered(tmp_path: Path):
    wrapper = tmp_path / "harness"
    wrapper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    entries = {
        _NATIVE_ASK: {
            "id": _NATIVE_ASK,
            "display_name": "Grok Floor",
            "executable": str(wrapper),
            "argv": ["{executable}", "agent", "stdio"],
            "mcp_delivery": "session_array",
            "routing": "native_ask",
            "min_sandbox": "standard",
        },
        _OWN_FLOOR: _session_config(
            _OWN_FLOOR, str(wrapper), capabilities=["crew_tools"], min_sandbox="standard"
        ),
        _OWN_NO_FLOOR: _session_config(_OWN_NO_FLOOR, str(wrapper), capabilities=["crew_tools"]),
        _SEAT: _session_config(_SEAT, str(wrapper), capabilities_from="claude"),
    }
    harnesses = tmp_path / "harnesses.json"
    harnesses.write_text(json.dumps(entries), encoding="utf-8")
    backend_install.clear_probe_cache()
    ids = load_and_register_operator_descriptors(path=harnesses)
    assert sorted(ids) == sorted(entries)
    yield ids
    _reset_registered_backends()
    _reset_operator_register()
    _reset_operator_diagnostics()
    backend_install.clear_probe_cache()


@pytest.fixture
def sandbox_off(monkeypatch: pytest.MonkeyPatch):
    """``agent.sandbox: "off"`` on a host with a working backend; floors settable."""
    from kiro_crew import sandbox

    cfg = KiroCrewConfig()
    cfg.agent.sandbox = "off"
    cfg.agent.harness_sandbox = {}
    monkeypatch.setattr(KiroCrewConfig, "load", classmethod(lambda cls: cfg))
    monkeypatch.setattr(sandbox, "configured_sandbox_mode", lambda: "off")
    monkeypatch.setattr(platform_compat, "IS_WINDOWS", False)
    monkeypatch.setattr(sandbox, "_governance_sandbox_floor", lambda: None)
    monkeypatch.setattr(sandbox, "detect_backend", lambda **_: "namespace")
    monkeypatch.setattr(sandbox, "_inside_kirocrew_sandbox", lambda: False)
    monkeypatch.setattr(sandbox, "_allow_unsandboxed_exec", lambda: False)
    return cfg


def test_registration_records_the_declared_floor(registered) -> None:
    assert registered_min_sandbox(_NATIVE_ASK) == "standard"
    assert registered_min_sandbox(_OWN_FLOOR) == "standard"
    assert registered_min_sandbox(_OWN_NO_FLOOR) == ""
    _reset_registered_backends()
    assert registered_min_sandbox(_NATIVE_ASK) == ""


@pytest.mark.parametrize(
    "backend,mode,floors,expected",
    [
        (_NATIVE_ASK, "off", {}, "standard"),
        (_OWN_FLOOR, "off", {}, "standard"),
        # Absent min_sandbox: unchanged.
        (_OWN_NO_FLOOR, "off", {}, "off"),
        (_SEAT, "off", {}, "off"),
        # Both floors: the higher wins, and neither lowers the configured tier.
        (_OWN_FLOOR, "off", {_OWN_FLOOR: "strict"}, "strict"),
        (_OWN_FLOOR, "off", {_OWN_FLOOR: "auto"}, "standard"),
        (_OWN_NO_FLOOR, "off", {_OWN_NO_FLOOR: "auto"}, "standard"),
        (_NATIVE_ASK, "strict", {}, "strict"),
    ],
)
def test_the_declared_floor_raises_the_session_tier(
    registered, backend: str, mode: str, floors: dict, expected: str
) -> None:
    from kiro_crew.sandbox_tiers import _SANDBOX_MODE_ALIASES

    got = gate.harness_sandbox_mode(backend, mode, floors)
    assert _SANDBOX_MODE_ALIASES.get(got, got) == _SANDBOX_MODE_ALIASES.get(expected, expected)


@pytest.mark.asyncio
async def test_sandbox_off_does_not_hold_back_a_floored_descriptor_at_setup(
    registered, sandbox_off, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(prerequisite_module, "find_kiro_cli_candidates", lambda *args, **kwargs: [])
    service = KiroPrerequisiteService(home=tmp_path, environ={}, audit_writer=_no_audit)
    status = await service.snapshot(force=True)
    blocked = status["sandbox_blocked_backends"]
    assert _NATIVE_ASK not in blocked
    assert _OWN_FLOOR not in blocked
    # No declared floor: still held back, as before.
    assert _OWN_NO_FLOOR in blocked
    # A builtin's clone starts unmasked like the builtin, so it was never held back.
    assert _SEAT not in blocked


@pytest.mark.parametrize("backend", [_NATIVE_ASK, _OWN_FLOOR])
def test_pre_session_refusal_and_the_preflight_agree_on_the_floored_tier(
    registered, sandbox_off, backend: str
) -> None:
    from kiro_crew.dashboard.handlers.core_config_patch import _acp_backend_sandbox_refusal

    tier = gate.configured_harness_sandbox_mode(backend)
    assert tier != "off"
    assert gate.sandbox_floor_refusal(backend, tier) == ""
    assert _acp_backend_sandbox_refusal(backend) == ""
    hidden = launch_mod._sandbox_preflight(backend, tier)
    assert os.path.join(os.path.expanduser("~"), ".ssh") in hidden


def test_an_unfloored_enforced_descriptor_is_still_refused(registered, sandbox_off) -> None:
    tier = gate.configured_harness_sandbox_mode(_OWN_NO_FLOOR)
    assert tier == "off"
    assert "credential mask" in gate.sandbox_floor_refusal(_OWN_NO_FLOOR, tier)


def test_an_agent_harness_sandbox_floor_still_combines(registered, sandbox_off) -> None:
    sandbox_off.agent.harness_sandbox = {_OWN_FLOOR: "strict"}
    assert gate.configured_harness_sandbox_mode(_OWN_FLOOR) == "strict"
