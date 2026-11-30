---
title: Directive tools (monitor_start and others) never apply on claude-agent-acp 0.109+, which titles MCP calls "<server>: <tool>"
labels: bug
declined: already reported as https://github.com/kirodotdev/KiroCrew/issues/43182 (fix in open PR https://github.com/kirodotdev/KiroCrew/pull/43455)
fork-fix: billygerhard/KiroCrew 2baaccc9d0 (evidence only; leave it out of the filed body)
---

## What happens

On the Claude backend, a session directive tool (`monitor_start`, `monitor_stop`, `monitor_update`, `reset_conversation` and the others in `DIRECTIVE_TOOLS`) returns its non-committal "requested" text, but nothing is applied. `monitor_inspect` on the next turn shows `"monitor": null`. Every such call from a Claude chat fails this way. kiro-cli and the other harnesses are unaffected.

`gateway.log` shows the same three lines for each call:

```
session-directive NOT APPLIED: marker present but the tool call carried no core-MCP identity and no out-of-band record was parked (tool_call_id=toolu_…, mcp_server_name='', tool_name='', expected mcp_server_name='kirocrew-core') … that session's queue currently holds 1 parked record(s)
session-directive NO CALL INPUT for dashboard:chat-…: … no input digest exists to claim on.
session-directive UNCLAIMED_AT_TURN_END session_key='dashboard:chat-…' count=1 record_digests=('monitor_start:…',)
```

The record was parked by the server, but the consumer never recorded an input digest to claim it with.

## Cause

claude-agent-acp 0.109.1 (the Homebrew global auto-updated to it on 2026-11-29) changed the title of an MCP `tool_call`. `GenericReporter.toolUse` in `dist/tool-calls/reporters/interaction.js` now returns `title: "${mcp.server}: ${mcp.tool}"`, e.g. `kirocrew-core: monitor_start`. Earlier versions passed Claude's raw tool name `mcp__kirocrew-core__monitor_start` through as the title. The raw name is still on the frame, in `_meta.claudeCode.toolName` and the new top-level `name`.

On upstream `main` (checked at b3decb4fbc), every consumer resolves the directive tool from the wire title only:

- `src/kiro_crew/dashboard/chat_turn/tool_rows.py:547` (the initial `tool_call`, where the input digest is recorded)
- `src/kiro_crew/messaging/directive_tracker.py:126`
- `src/kiro_crew/dashboard/session_directive_apply.py:170`

All three pass `event.wire_title` to `session_directive.directive_tool_from_call` (`session_directive.py:678`). Its Claude branch (`:726`) accepts only the `mcp__kirocrew-core__<tool>` spelling. Claude frames carry no `_meta.kiro` identity, so with the new title nothing resolves, `_pending_input_digest` is never written, and the parked record can't be claimed.

The parser already reads the trusted name. `claude_mcp_stamp` (`acp/_dispatch_parts/tool_call_identity.py:270`) puts `_meta.claudeCode.toolName` on `AcpEvent.claude_mcp_tool_name` for the initial `tool_call`. The directive path just never consults it.

## Expected

On the Claude backend, a directive call is identified from the adapter's own `_meta.claudeCode.toolName` stamp (`claude_mcp_tool_name`), never from the title, which this adapter version shows has a display format that can change. Suggested shape:

- In all three call sites, resolve with `claude_mcp_tool_name` first, falling back to `wire_title` for other harnesses (KAS `@server/tool`, opencode `server_tool`).
- The refinement (`tool_call_update`) carries the complete `rawInput` but no stamp. It already inherits the resolved tool through `_pending_dir_for_digest` by `tool_call_id`, so that path needs no change.
- Optionally accept the new `"<server>: <tool>"` title as well. It's the adapter's own field, and like the existing title branches it's a selector, not a grant.

## Suggested tests

- A 0.109-shaped Claude turn: an initial `tool_call` titled `kirocrew-core: monitor_start` with `claude_mcp_tool_name="mcp__kirocrew-core__monitor_start"` and `{}` input, then a refinement with the full input and no stamp. The parked record is claimed and `monitor_start` is applied once.
- The same turn with no stamp and the new title resolves nothing (or resolves, if the title branch is added), so the test pins whichever behaviour is chosen.
- A Bash call whose command or description reads `kirocrew-core: monitor_start` still resolves nothing.
- The existing legacy-title Claude turn (`mcp__kirocrew-core__monitor_start` on the refinement) still arms.
