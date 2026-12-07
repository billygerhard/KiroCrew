---
title: A crew member can't use the shared memory store, so every specialist agent starts with no preferences or lessons
labels: enhancement
issue: https://github.com/kirodotdev/KiroCrew/issues/48900
fork-evidence: billygerhard/KiroCrew kc-live b01c155dfc, measured 2026-12-03 (evidence only; leave it out of the filed body)
---

## What happens

Every crew member created with `kirocrew agent create` (or the dashboard) gets its own new, empty memory store, and there's no way to point it at the shared store instead. Upstream `main` 66f3ff5f9b:

- `src/kiro_crew/cli_commands_agent.py:266`: `--memory-store` other than the default is refused: `"Error: members receive an empty member memory store automatically"`
- `src/kiro_crew/cli_commands_agent.py:383`: `agent update` refuses any change: `"Error: a member's memory cannot be rebound or shared"`

On one single-owner install, four members (`reviewer`, `build`, `design`, `bulk`) each had **0** semantic facts in their stores, while the global store the default agent uses had **3,353**: the owner's preferences, coding conventions and corrections learned from earlier mistakes. So a code reviewer member reviews without any of the owner's saved rules, and a build member repeats mistakes the default agent already learned not to make.

## Why it matters

Members are the designed way to make specialist variants of the default agent. On every rebuild Kiro Crew re-applies its own setup (grants, managed servers) to a member's agent spec (`agent_materialization/fork_refresh.py`), which is exactly what a narrowed variant needs. For example, one agent per project that loads only that project's MCP servers to cut per-chat connector processes. But turning a variant into a member costs it all accumulated memory. So users either live with memoryless specialists, or hand-copy `kirocrew.json` into unregistered specs that never get refreshed and silently go stale.

Private member memory makes sense where several people share a Crew. On a single-owner install it only takes memory away.

## Expected

An owner-only option to bind a member to the shared default store, at create and at update, for example `kirocrew agent create <name> --memory-store default` and the same in the dashboard's member settings. The private store should stay the default. Lessons and facts written by a member bound this way go to the shared store like the default agent's do.

If rebinding an existing member is a problem (its private store already has data), creating a member bound to the shared store, and refusing rebinding later, would still solve this.
