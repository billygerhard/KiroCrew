"""A Claude seat's MCP calls are named by claude-agent-acp's own stamp.

Claude seats are harnesses.json backends (``claude-seat1`` .. ``claude-seat5``)
that declare ``capabilities_from: "claude"`` and run the same claude-agent-acp
as the built-in ``claude`` backend. The adapter's ``_meta.claudeCode.toolName``
stamp was only read when the backend id was literally ``claude``, so on every
seat the stamp was dropped, ``monitor_start`` was never recognised, its input
was never digested and the parked directive went unclaimed: no monitor armed
from a seat chat (gateway.log, 2026-11-30: "session-directive NOT APPLIED ...
no core-MCP identity"). 149f11ac98 fixed the consumer side; its test fed an
event with the stamp already filled in, so it never saw the parser drop it.
"""

from __future__ import annotations

import pytest

from kiro_crew.acp._dispatch_parts.tool_call_identity import claude_mcp_stamp
from kiro_crew.agent_sdk.capability_inheritance import (
    forget_capabilities_from,
    record_capabilities_from,
)

STAMP = "mcp__kirocrew-core__monitor_start"
FRAME = {
    "sessionUpdate": "tool_call",
    "toolCallId": "toolu_seat",
    "title": "kirocrew-core: monitor_start",
    "kind": "other",
    "_meta": {"claudeCode": {"toolName": STAMP}},
}


@pytest.fixture
def claude_seat():
    record_capabilities_from("claude-seat9", "claude")
    yield "claude-seat9"
    forget_capabilities_from("claude-seat9")


def test_the_builtin_claude_backend_keeps_its_stamp():
    assert claude_mcp_stamp(FRAME, backend="claude") == STAMP


def test_a_claude_seat_keeps_its_stamp(claude_seat):
    assert claude_mcp_stamp(FRAME, backend=claude_seat) == STAMP


def test_a_backend_that_does_not_speak_claude_gets_none():
    assert claude_mcp_stamp(FRAME, backend="claude-seat-unregistered") == ""
    assert claude_mcp_stamp(FRAME, backend="codex") == ""


def test_a_seat_frame_without_the_claude_block_is_not_trusted(claude_seat):
    frame = {k: v for k, v in FRAME.items() if k != "_meta"}
    assert claude_mcp_stamp(frame, backend=claude_seat) == ""


def test_a_seat_builtin_tool_keeps_its_own_name(claude_seat):
    # As on the built-in claude backend: the stamp names built-ins too, and no
    # directive reader takes one for a core MCP tool.
    from kiro_crew.session_directive import directive_tool_from_call

    frame = {**FRAME, "title": "ls", "_meta": {"claudeCode": {"toolName": "Bash"}}}
    assert claude_mcp_stamp(frame, backend=claude_seat) == "Bash"
    assert claude_mcp_stamp(frame, backend="claude") == "Bash"
    assert not directive_tool_from_call("", "", "ls", claude_mcp_tool_name="Bash")
