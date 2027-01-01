"""A directive requested from claude-agent-acp 0.109 is named by the adapter's stamp."""

from __future__ import annotations

import pytest
from test_session_directive_input_digest import (  # noqa: F401 - _clean_queue is a fixture
    CALL_ARGS,
    _clean_queue,
    _drive,
    _stub_state,
    _tool_text,
)

from kiro_crew.acp.types import (
    EVENT_COMPLETE,
    EVENT_TEXT_CHUNK,
    EVENT_TOOL_CALL,
    EVENT_TOOL_CALL_UPDATE,
    EVENT_TOOL_RESULT,
    AcpEvent,
)
from kiro_crew.dashboard import directive_queue
from kiro_crew.dashboard.chat_utils import effective_session_key


@pytest.mark.asyncio
async def test_a_claude_0109_turn_arms_from_the_adapter_stamp(tmp_path, monkeypatch):
    """claude-agent-acp 0.109 titles an MCP call ``<server>: <tool>``, so the
    title names no ``mcp__`` tool any more. The first frame's
    ``_meta.claudeCode.toolName`` stamp (claude_mcp_tool_name) names it, and
    the refinement, which carries the complete input but no stamp, inherits it.
    Before the fix no loop from a Claude chat armed (2026-11-29)."""
    state = _stub_state(tmp_path)
    slot = state.get_or_create_slot("claude-0109")
    slot._titled = True
    frames = [
        AcpEvent(
            kind=EVENT_TOOL_CALL,
            tool_call_id="tc-cl9",
            title="kirocrew-core: monitor_start",
            wire_title="kirocrew-core: monitor_start",
            tool_kind="other",
            tool_name="",
            mcp_server_name="",
            raw_tool_params={},
            claude_mcp_tool_name="mcp__kirocrew-core__monitor_start",
        ),
        AcpEvent(
            kind=EVENT_TOOL_CALL_UPDATE,
            tool_call_id="tc-cl9",
            title="kirocrew-core: monitor_start",
            wire_title="kirocrew-core: monitor_start",
            raw_tool_params=CALL_ARGS,
        ),
        AcpEvent(
            kind=EVENT_TOOL_RESULT,
            tool_call_id="tc-cl9",
            tool_output=_tool_text(),
            tool_final=True,
        ),
        AcpEvent(kind=EVENT_TEXT_CHUNK, text="ok"),
        AcpEvent(kind=EVENT_COMPLETE),
    ]
    spy = await _drive(state, slot, frames, monkeypatch)
    spy.assert_called_once()
    assert spy.call_args.args[3] == "monitor_start"
    assert directive_queue.depth(effective_session_key(slot)) == 0, "record consumed"
