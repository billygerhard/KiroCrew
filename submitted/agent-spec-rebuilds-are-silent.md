---
title: Agent spec rebuilds happen silently; nothing tells the user an agent changed or a copied spec went stale
labels: enhancement
issue: https://github.com/kirodotdev/KiroCrew/issues/48899
fork-evidence: billygerhard/KiroCrew kc-live b01c155dfc, 2026-12-03 (evidence only; leave it out of the filed body)
---

## What happens

Kiro Crew rewrites `~/.kiro/agents/kirocrew.json` on every gateway start and on every MCP sync. `sync_discovered_servers()` (`src/kiro_crew/mcp_discovery.py:667` on upstream `main` 66f3ff5f9b) runs `install_agent()` unconditionally, and `config_watch.py` rebuilds specs when `agent.model` or role models change. Fork refresh then rewrites every crew member's spec on top.

None of this is visible in the dashboard:

- A rebuild that adds or removes servers, tools or prompt text shows no notice, and there's no "last rebuilt" time or diff anywhere.
- When fork refresh changes a member's behaviour, the user is never told. For example, it flips `includeMcpJson` to false, so every server the member only got from the global `mcp.json` disappears from its next session. `_report_mcp_json_merge_pinned_off` (`agent_materialization/fork_refresh.py:35`) writes only a logger warning and an SEL record, and its own message tells the user to fix the spec, in a place the user doesn't look.
- A user-made spec copied from `kirocrew.json` (a common way to make a narrowed variant) never gets refreshed. It silently drifts from the source as servers and tools are added, with no warning.

A user's only way to learn that an agent changed is to diff JSON files by hand or read the gateway log.

## Expected

1. After a rebuild that changed a spec, a dashboard notice saying which agent changed and what was added or removed (servers, tools, allowed tools, prompt). One per rebuild, not one per file.
2. On each agent's page, when its spec was last rebuilt and a diff against the previous version.
3. Anything fork refresh does that removes capability, like the `includeMcpJson` pin, shown to the user as a notice with the fix, not only logged.
4. Optionally, `kirocrew doctor` flags a spec in `~/.kiro/agents/` that looks derived from `kirocrew.json` but no longer matches its server set.
