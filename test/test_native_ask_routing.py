"""``routing: "native_ask"``: a declared harnesses.json routing with the credential mask.

A ``native_ask`` harness asks over ``session/request_permission`` in its own default
mode. It is DECLARED, not enforced (the session is never refused for it), but its
child still runs under the OS credential mask, every allow it is sent is its
allow-once, and a prompt cannot run its own always-approve command.

The fixture corpus under ``test/fixtures/operator_harness_frames/grok/`` is a live
capture from Grok Build 1.0.96 (``grok agent stdio``), one tool call per file.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from acp_runtime_helpers import _fast_no_report_ceiling  # noqa: F401
from acp_runtime_helpers import _pinned_kiro_cli_version  # noqa: F401
from acp_runtime_helpers import _make_runtime, _register

from kiro_crew.acp._dispatch_parts.permission_requests import (
    build_permission_event,
    offered_allow_id,
)
from kiro_crew.acp.client import AcpError
from kiro_crew.acp.client_permissions import once_for_always
from kiro_crew.acp.harness import _reset_operator_register
from kiro_crew.acp.harness.descriptor import (
    HarnessDescriptor,
    PermissionConfig,
    validate_descriptor,
)
from kiro_crew.acp.harness.operator_registry import (
    _reset_operator_diagnostics,
    invalid_operator_harnesses,
    load_and_register_operator_descriptors,
)
from kiro_crew.acp.runtime import AcpSessionHandle
from kiro_crew.acp.types import OPTION_ALLOW_ALWAYS, JsonRpcMessage
from kiro_crew.agent_sdk import backend_install, tool_gate
from kiro_crew.agent_sdk.backends import (
    ACP_BACKEND_CODEX,
    ACP_BACKEND_PROMPT_COMMAND_ALLOWLIST,
    NATIVE_ASK_PROMPT_COMMANDS,
    Routing,
    answers_permission_once,
    prompt_command_issue,
    routing_for,
    selectable_backends,
)
from kiro_crew.agent_sdk.operator_backend_registry import _reset_registered_backends

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "operator_harness_frames" / "grok"


def _grok(**overrides) -> HarnessDescriptor:
    fields = dict(
        id="grok",
        display_name="Grok Build",
        executable="/opt/grok/bin/grok",
        argv=("{executable}", "agent", "stdio"),
        mcp_delivery="session_array",
        routing="native_ask",
        min_sandbox="standard",
    )
    fields.update(overrides)
    return HarnessDescriptor(**fields)


# ── descriptor validation ──────────────────────────────────────────────────


def test_a_native_ask_descriptor_with_a_sandbox_floor_is_valid_and_selectable():
    descriptor = _grok()
    assert validate_descriptor(descriptor, taken_ids=set()) == []
    assert descriptor.selectable


@pytest.mark.parametrize("min_sandbox", ["", "off"])
def test_native_ask_requires_a_sandbox_floor(min_sandbox):
    reasons = validate_descriptor(_grok(min_sandbox=min_sandbox), taken_ids=set())
    assert any("native_ask" in r and "min_sandbox" in r for r in reasons), reasons


@pytest.mark.parametrize(
    "block, tokens, where",
    [
        ("argv", ("{executable}", "agent", "--always-approve", "stdio"), "argv[2]"),
        ("argv", ("{executable}", "agent", "--YOLO", "stdio"), "argv[2]"),
        ("agent_args", ("--permission-mode=bypassPermissions",), "agent_args[0]"),
        ("model_args", ("--dangerously-skip-permissions",), "model_args[0]"),
    ],
)
def test_an_auto_approve_token_is_refused_by_position_not_text(block, tokens, where):
    reasons = validate_descriptor(_grok(**{block: tokens}), taken_ids=set())
    hits = [r for r in reasons if "permission prompts off" in r]
    assert len(hits) == 1, reasons
    assert hits[0].startswith(where) or f" {where} " in f" {hits[0]}"
    offending = [t for t in tokens if t != "{executable}" and "-" in t]
    assert not any(t in hits[0] for t in offending)


def test_native_ask_forbids_a_permission_config():
    reasons = validate_descriptor(
        _grok(permission_config=PermissionConfig(option="mode", value="default")),
        taken_ids=set(),
    )
    assert any("permission_config is only meaningful" in r for r in reasons), reasons


def test_an_auto_approve_token_is_not_refused_on_other_routings():
    descriptor = _grok(
        routing="session_config",
        permission_config=PermissionConfig(option="mode", value="default"),
        argv=("{executable}", "--yolo-docs"),
        min_sandbox="",
    )
    assert validate_descriptor(descriptor, taken_ids=set()) == []


# ── registration ───────────────────────────────────────────────────────────


@pytest.fixture
def wrapper(tmp_path):
    path = tmp_path / "grok"
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


@pytest.fixture
def registered(tmp_path, wrapper):
    entries = {
        "grok": {
            "id": "grok",
            "display_name": "Grok Build",
            "executable": wrapper,
            "argv": ["{executable}", "agent", "stdio"],
            "model_source": "acp_advertised",
            "mcp_delivery": "session_array",
            "routing": "native_ask",
            "min_sandbox": "standard",
        },
        "grok-unfloored": {
            "id": "grok-unfloored",
            "display_name": "Grok Unfloored",
            "executable": wrapper,
            "argv": ["{executable}", "agent", "stdio"],
            "routing": "native_ask",
        },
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


def test_a_native_ask_descriptor_registers_as_a_selectable_native_ask_backend(registered):
    assert "grok" in registered
    assert routing_for("grok") is Routing.NATIVE_ASK
    assert "grok" in selectable_backends()


def test_a_native_ask_descriptor_without_a_floor_is_refused_at_load(registered):
    assert "grok-unfloored" not in registered
    assert "grok-unfloored" not in selectable_backends()
    assert invalid_operator_harnesses()


def test_registration_adds_the_prompt_command_allowlist_and_reset_removes_it(registered):
    assert ACP_BACKEND_PROMPT_COMMAND_ALLOWLIST["grok"] == NATIVE_ASK_PROMPT_COMMANDS
    _reset_registered_backends()
    assert "grok" not in ACP_BACKEND_PROMPT_COMMAND_ALLOWLIST


# ── declared, not enforced; the credential mask still applies ─────────────


def test_native_ask_is_declared_not_enforced(registered):
    assert Routing.NATIVE_ASK not in tool_gate.ENFORCED_ROUTINGS
    assert not tool_gate.is_enforced("grok")
    verdict, reason = tool_gate.routing_verdict("grok")
    assert verdict is tool_gate.Verdict.INDETERMINATE
    assert "without asking" in reason
    # A non-ROUTED verdict does not refuse the session.
    tool_gate.enforce_runtime_routing("grok", reason)
    assert "allow rules" in tool_gate.remediation_for("grok")


def test_a_native_ask_child_gets_the_credential_mask(registered):
    assert tool_gate.masks_credentials("grok")
    hidden = tool_gate.adapter_hidden_credential_dirs("grok")
    home = os.path.expanduser("~")
    for leaf in (".ssh", ".aws"):
        assert os.path.join(home, leaf) in hidden, hidden
    # The same floor as an enforced harness, minus that harness's own credential.
    codex = set(tool_gate.adapter_hidden_credential_dirs(ACP_BACKEND_CODEX))
    assert codex <= set(hidden)
    expose = tool_gate.adapter_expose_files("grok", hidden)
    assert os.path.join(home, ".ssh", "known_hosts") in expose


def test_an_unmasked_spawn_of_a_native_ask_harness_is_refused(registered, monkeypatch):
    import kiro_crew.sandbox as sandbox_mod

    monkeypatch.setattr(sandbox_mod, "credential_mask_applies", lambda mode: False)
    assert "credential mask" in tool_gate.sandbox_floor_refusal("grok", "off")
    with pytest.raises(tool_gate.ToolGateUnroutable):
        tool_gate.enforce_sandbox_floor("grok", "off")
    monkeypatch.setattr(sandbox_mod, "credential_mask_applies", lambda mode: True)
    assert tool_gate.sandbox_floor_refusal("grok", "auto") == ""


def test_a_masked_native_ask_session_takes_the_per_chat_mcp_path(registered, monkeypatch):
    import kiro_crew.sandbox_spawn as sandbox_spawn
    from kiro_crew.mcp_gateway.session_confinement import uses_shared_backends

    monkeypatch.setattr(sandbox_spawn, "credential_mask_applies", lambda mode: True)
    assert not uses_shared_backends("grok", "auto")


def test_an_unregistered_id_gets_no_mask():
    assert not tool_gate.masks_credentials("grok-not-registered")
    assert tool_gate.adapter_hidden_credential_dirs("grok-not-registered") == ()


# ── allow-once only ────────────────────────────────────────────────────────


def test_only_a_native_ask_backend_is_answered_once(registered):
    assert answers_permission_once("grok")
    assert not answers_permission_once(ACP_BACKEND_CODEX)


def _fixture_frames(name: str) -> tuple[dict, list[dict]]:
    lines = (FIXTURES / name).read_text(encoding="utf-8").splitlines()
    return json.loads(lines[0])["_meta"], [json.loads(line) for line in lines[1:] if line]


def _ask(name: str) -> JsonRpcMessage:
    _meta, frames = _fixture_frames(name)
    frame = next(f for f in frames if f.get("method") == "session/request_permission")
    return JsonRpcMessage(id=frame["id"], method=frame["method"], params=frame["params"])


@pytest.mark.asyncio
async def test_an_always_press_answers_grok_allow_once_not_allow_edits_session(registered):
    rt, _, proc = _make_runtime()
    rt._acp_backend = "grok"
    queues = _register(rt, "grok-session-1")
    handle = AcpSessionHandle("grok-session-1", queues["grok-session-1"], rt)
    event, recorded = build_permission_event(_ask("write-permission-live.jsonl"))
    assert recorded is not None and recorded["always"] == "allow-edits-session"
    handle._permission_options[event.request_id] = recorded
    handle._permission_gate_events[event.request_id] = event
    approved = await handle.approve_tool(event.request_id, option_id=OPTION_ALLOW_ALWAYS)
    assert approved
    answer = json.loads(proc.stdin.write.call_args.args[0].decode())
    assert answer["result"]["outcome"] == {"outcome": "selected", "optionId": "allow-once"}


# ── prompt commands ────────────────────────────────────────────────────────


def test_grok_always_approve_command_is_refused_and_read_only_ones_pass(registered):
    assert prompt_command_issue("grok", ["/always-approve on"])
    assert prompt_command_issue("grok", ["  /yolo"])
    assert prompt_command_issue("grok", ["/compact"]) == ""
    assert prompt_command_issue("grok", ["what does /always-approve do?"]) == ""


@pytest.mark.asyncio
async def test_the_shared_runtime_prompt_path_refuses_the_command_before_the_wire(registered):
    rt, _, proc = _make_runtime()
    rt._acp_backend = "grok"
    queues = _register(rt, "grok-session-1")
    handle = AcpSessionHandle("grok-session-1", queues["grok-session-1"], rt)
    with pytest.raises(AcpError, match="harness's own command"):
        async for _event in handle.prompt("/always-approve on"):
            pass
    proc.stdin.write.assert_not_called()
    assert handle._turn_done.is_set()


# ── live fixture replay ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "name, kind, always_id",
    [
        ("write-permission-live.jsonl", "edit", "allow-edits-session"),
        ("shell-permission-live.jsonl", "execute", "always-allow"),
        ("web-fetch-permission-live.jsonl", "fetch", "allow-always-domain"),
        ("mcp-tool-permission-live.jsonl", "other", "always-allow"),
    ],
)
def test_a_recorded_grok_permission_request_is_answered_allow_once(name, kind, always_id):
    meta, frames = _fixture_frames(name)
    assert meta["recorded"] == "live"
    message = _ask(name)
    assert message.params["toolCall"]["kind"] == kind
    # Every frame of the call is one the tool-call parser accepts.
    assert any(f["params"]["update"].get("sessionUpdate") == "tool_call" for f in frames[:-1])
    event, recorded = build_permission_event(message)
    assert recorded is not None
    assert recorded["once"] == "allow-once"
    assert recorded["always"] == always_id
    assert recorded["reject"] == "reject-once"
    # An "always" is answered with Grok's allow-once, by the offered kind.
    once = once_for_always(OPTION_ALLOW_ALWAYS, recorded)
    assert offered_allow_id(once, event, always=False) == "allow-once"
