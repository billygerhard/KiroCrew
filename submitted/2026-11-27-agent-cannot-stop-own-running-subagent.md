---
title: An agent can't stop a sub-agent it started once that run is running
labels: enhancement
issue: https://github.com/kirodotdev/KiroCrew/issues/45042
---

## What happens

A parent session can start, steer, continue and release its own sub-agents, but it has no way to stop one that is already running:

- `spawn_release` cancels a run only while it is still queued. On a running run it answers `conversation_busy: run <id> is in flight`.
- `spawn_steer` with the default `mode=interrupt` is refused on Claude ACP runs with `steer_unsupported: this run's backend cannot guarantee a mid-turn steer — use mode='follow_up'`. A follow-up is delivered only after the run's whole turn ends, so it can't stop or narrow the run.
- The dashboard can stop the run: **Stop** (`POST /api/spawn/stop-all`) and the per-card ✕ (`DELETE /api/spawn/{agent_id}`). `stop-all` requires the dashboard owner and refuses app tokens ("app tokens cannot stop dashboard subagent waves … Stop them from the dashboard instead."). No MCP tool reaches either route.

So the agent that started a run can see that the run is wrong but can't end it. Its options are to tell the user to press Stop, or to kill the run's `claude-agent-acp` process from a shell. The second works, but it goes around the owner check and leaves the card marked **failed** with a **Retry failed** button. Pressing that button starts the unwanted run again.

## How it was hit

The parent queued worker A (blocked on host memory). A new bug came in, so the parent tried to cancel A with `spawn_release` and spawn a combined worker B. A started in the same second, so `spawn_release` returned `conversation_busy`, and A and B were then both building the same feature on the same branch name. Neither could be steered with `interrupt`. The parent ended up running `kill <pid>` on A's agent process. A's queued `follow_up` was then promoted to a new queued run, and the parent had to cancel that separately.

Checked on upstream `main` at b3decb4fbc: `src/kiro_crew/dashboard/messaging_api/run_control.py` (`api_spawn_stop_all`, `api_spawn_release`), and `src/kiro_crew/dashboard/server_runtime/mcp_routes.py` for the route list.

## Expected

An MCP tool, e.g. `spawn_stop(agent_id)`, scoped to the caller's own runs:

- It stops a running or queued run only when the calling session is that run's parent. Any other run is refused with the same scope refusal the other `spawn_*` tools use. There's no bulk form, so `stop-all` stays dashboard-only.
- The run ends as **cancelled by its parent session**, the same terminal state a queued `spawn_release` produces. It doesn't end as failed, so no **Retry failed** is offered.
- Pending `follow_up` continuations for that run are dropped, not promoted to a new queued run.

This keeps the owner-only rule for stopping other sessions' work while letting a parent clean up its own.

## Suggested tests

- A parent stops its own running run: the run ends as cancelled by parent, its process exits, and the card shows no Retry failed.
- A session tries to stop a run it didn't start: refused, and the run keeps going.
- Stopping a run with a queued `follow_up`: the follow-up never starts.
- Stopping a queued run behaves exactly like `spawn_release` does today.
- `POST /api/spawn/stop-all` still refuses app tokens.
