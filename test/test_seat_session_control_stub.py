"""A Claude seat mounts the gateway's session-control stub, in its exact shape only.

A conductor opens and drives chats through the dashboard server, one of Crew's
identity-bound servers. A ``harnesses.json`` seat that inherits claude's capabilities
admits the gateway's broker stub for it, bound to this session's token, for an agent
whose ``tools`` name it. Every look-alike, every other harness and every narrowed
spec stays withheld. Each withheld case first mounts the genuine stub, so a
projection that admits nothing fails too.
"""

from __future__ import annotations

import json

import pytest

from kiro_crew import agent as agent_mod
from kiro_crew.acp import session_mcp
from kiro_crew.agent_sdk.capability_inheritance import (
    forget_capabilities_from,
    record_capabilities_from,
    record_declared_capabilities,
)
from kiro_crew.mcp_gateway import STUB_MODULE
from kiro_crew.mcp_gateway.claim import STUB_SESSION_TOKEN_ENV
from kiro_crew.mcp_gateway.session_servers import attach_stub_session_token
from kiro_crew.mcp_work import SERVER_NAME as _WORK
from kiro_crew.members import MEMBER_DISPATCH_SERVER as _DASH
from kiro_crew.providers.mirrors.descriptor_array import DescriptorArrayProjection
from kiro_crew.providers.mirrors.identity import identity_bound_crew_servers
from kiro_crew.providers.mirrors.opencode import opencode_projection

_TOKEN = "session-token-a"
_SEAT = "stub-test-seat"
_DECLARED = "stub-test-declared"
_ENTRY = {"command": "/opt/kirocrew", "args": ["mcp-dashboard"]}


@pytest.fixture(autouse=True)
def backends():
    record_capabilities_from(_SEAT, "claude")
    record_declared_capabilities(_DECLARED, ["crew_tools", "member_tools"])
    yield
    forget_capabilities_from(_SEAT)
    forget_capabilities_from(_DECLARED)


@pytest.fixture
def spec(tmp_path, monkeypatch):
    """Write the agent spec the projection reads."""
    d = tmp_path / "agents"
    d.mkdir()
    monkeypatch.setattr(agent_mod, "KIRO_AGENTS_DIR", d)
    monkeypatch.setattr(agent_mod, "_KIRO_MCP_JSON", tmp_path / "settings-mcp.json")
    monkeypatch.setattr(session_mcp, "ensure_agent_materialized", lambda _a: True)
    monkeypatch.setattr(session_mcp, "managed_mcp_spec_entry", lambda name, **kwargs: None)
    monkeypatch.setattr(session_mcp, "_mcp_registry_mode", lambda: False)

    def write(*, servers=None, tools=None, **extra) -> None:
        body = {
            "name": "kirocrew",
            "mcpServers": {_DASH: _ENTRY} if servers is None else servers,
            "tools": [f"@{_DASH}"] if tools is None else tools,
            **extra,
        }
        (d / "kirocrew.json").write_text(json.dumps(body), encoding="utf-8")

    write()
    return write


def _stub(server: str = _DASH, *, token: str = _TOKEN, **over) -> dict:
    shaped = {
        "name": server,
        "command": "/usr/bin/python3",
        "args": ["-m", STUB_MODULE, "--server", server, "--socket", "/run/gw.sock"],
        "env": [],
    }
    return {**attach_stub_session_token([shaped], token)[0], **over}


def _mounted(*stubs: dict, backend: str = _SEAT, session_token: str = _TOKEN) -> dict[str, dict]:
    projection = DescriptorArrayProjection(backend).session_projection(
        "kirocrew",
        session_key="dashboard:one",
        session_token=session_token,
        stub_server_names=tuple(sorted({s["name"] for s in stubs})),
        stub_elements=stubs,
    )
    return {e["name"]: e for e in projection.params["mcpServers"]}


def test_a_seat_mounts_the_session_bound_stub_as_given(spec):
    stub = _stub()
    mounted = _mounted(stub)
    assert mounted.get(_DASH) == stub
    # The stub token is the only credential it carries.
    assert [p["name"] for p in mounted[_DASH]["env"]] == [STUB_SESSION_TOKEN_ENV]


def test_a_spec_described_entry_is_never_mounted(spec):
    assert _DASH in _mounted(_stub())
    assert _DASH not in _mounted()


@pytest.mark.parametrize("backend", [_DECLARED, "stub-test-unknown"])
def test_a_harness_that_is_no_builtins_clone_is_refused(spec, backend):
    assert _DASH in _mounted(_stub())
    assert _DASH not in _mounted(_stub(), backend=backend)


def test_builtin_opencode_is_unchanged(spec):
    projection = opencode_projection(
        "kirocrew",
        session_token=_TOKEN,
        stub_server_names=(_DASH,),
        stub_elements=[_stub()],
    )
    assert _DASH not in {e["name"] for e in projection.params["mcpServers"]}


_PAIR = {"name": STUB_SESSION_TOKEN_ENV, "value": _TOKEN}
_LOOK_ALIKES = {
    "no token": _stub(env=[]),
    "another session's token": _stub(token="session-token-b"),
    "two tokens": _stub(env=[dict(_PAIR), dict(_PAIR)]),
    "extra env pair": _stub(env=[dict(_PAIR), {"name": "KIROCREW_SESSION_KEY", "value": "x"}]),
    "not the stub module": _stub(args=["-m", "kiro_crew.mcp_dashboard", "--server", _DASH]),
    "registers another server": _stub(args=["-m", STUB_MODULE, "--server", _WORK]),
    "registers two servers": _stub(args=["-m", STUB_MODULE, "--server", _DASH, "--server", _WORK]),
    "http transport": _stub(type="http", url="http://127.0.0.1:1"),
    "no command": _stub(command=""),
}


@pytest.mark.parametrize("stub", list(_LOOK_ALIKES.values()), ids=list(_LOOK_ALIKES))
def test_a_look_alike_is_withheld(spec, stub):
    assert _DASH in _mounted(_stub())
    assert _DASH not in _mounted(stub)


def test_a_session_with_no_token_mounts_none(spec):
    assert _DASH in _mounted(_stub())
    assert _DASH not in _mounted(_stub(), session_token="")
    assert _DASH not in _mounted(_stub(token=""), session_token="")


@pytest.mark.parametrize(
    "narrowed",
    [
        {"tools": ["@kirocrew-core"]},
        {"tools": []},
        {"servers": {_DASH: {**_ENTRY, "disabled": True}}},
        {"servers": {_DASH: {**_ENTRY, "disabledTools": ["session_stop"]}}},
        {"excludedTools": [f"@{_DASH}/session_stop"]},
        {"excludedTools": [f"@{_DASH}"]},
    ],
    ids=["not granted", "no tools", "disabled", "one tool off", "one excluded", "all excluded"],
)
def test_the_agents_own_restrictions_withhold_it(spec, narrowed):
    assert _DASH in _mounted(_stub())
    spec(**narrowed)
    assert _DASH not in _mounted(_stub())


def test_other_identity_bound_servers_stay_withheld(spec):
    others = sorted(identity_bound_crew_servers() - {_DASH, _WORK})
    assert others
    names = [_DASH, *others]
    spec(servers={n: _ENTRY for n in names}, tools=[f"@{n}" for n in names])
    mounted = _mounted(*(_stub(n) for n in names))
    assert _DASH in mounted
    assert not set(others) & set(mounted)


def test_a_switched_off_tool_withholds_any_server_on_a_seat(spec):
    """No seat seeds opencode's deny rules, so a narrowed server cannot stay mounted."""
    entry = {"command": "/opt/third-party", "args": []}
    spec(servers={"notes": entry}, tools=["@notes"])
    assert "notes" in _mounted()
    spec(servers={"notes": {**entry, "disabledTools": ["wipe"]}}, tools=["@notes"])
    assert "notes" not in _mounted()
