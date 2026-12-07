---
title: Writing a new agent spec restarts the shared MCP broker and cuts every open chat's tool calls mid-flight
labels: bug
issue: https://github.com/kirodotdev/KiroCrew/issues/48898
fork-evidence: billygerhard/KiroCrew kc-live b01c155dfc, gateway logs 2026-12-02 22:55 EST (evidence only; leave it out of the filed body)
---

## What happens

One process wrote two new agent spec files to `~/.kiro/agents/`. Neither agent was in use by any open chat. Kiro Crew then restarted the MCP gateway daemon (`gatewayd`) that serves pooled MCP servers to **every** session. About 15 seconds later the daemon had dropped all of its connections and cancelled every in-flight tool call. Every open chat saw its tools disappear and reported that "the gateway restarted". The main gateway process stayed up the whole time.

Timeline from one host (local time):

- `22:55:28`: two agent specs written (`genius-apps-agent.json`, `genius-unity-agent.json`). Both declare servers that were already pooled, including `kirocrew-core` and `kirocrew-cron`.
- `22:55:36`: the gateway re-reads the agent declarations.
- `22:55:41`: `gatewayd shutting down (connections=372)`
- `22:55:51`: `stub … detached with 1 in-flight request(s) -> cancelled` and `backend … recycled (killed): last stub detached with in-flight work`, repeated across backends. Cancelled calls included a long Unity build tool and several CI-wait tools.
- `22:55:56`: backends that missed the 5 s deadline are SIGKILLed; `gatewayd stopped`
- `22:55:59`: new `gatewayd listening`; about 10 chat runtimes are killed with `reason=provider shutdown`.

Tools were unavailable for about 18 s. Every chat that was mid-turn lost its current tool call.

## Cause

This is the intended path, and that is the problem. `_watch_mcp_declarations` (`src/kiro_crew/slack/gateway_runtime/mcp_broker.py:209` on upstream `main` 66f3ff5f9b) polls the agent specs every 15 s. When the declared launch set changes, it restarts the broker through `_apply_mcp_stub`, "which also resets the open chats".

The launch digest includes the declaring file. In `_launch_digest` (`src/kiro_crew/mcp_gateway/folder_use.py`) the comment reads: *"The declaring file is part of the launch: the same server added to one more agent is a new launch that agent's chats must pick up."* So adding a server that is already pooled to a brand-new agent counts as a launch change, and the whole broker restarts for every session.

That includes reserved `kirocrew-*` servers, even though the rewriter discards the hand-written command and launches its own managed invocation anyway (`rewriter: agent 'X' declares reserved server 'kirocrew-core' as command … launching the managed invocation … instead`). A declaration that cannot change what is launched still restarts everything.

## Expected

Writing an agent spec should not interrupt chats that don't use that agent, and it should never cancel tool calls that are already running.

1. **Use the no-restart path when it is enough.** `_refresh_mcp_overlays` already rebuilds agent overlays for the running broker without a restart, for app-installed specs, when every target the new spec needs is one the daemon already serves with the same launch. A new spec that only names already-pooled servers (here, every one of them) should go through it instead of `_apply_mcp_stub`.
2. **Reserved `kirocrew-*` declarations should not feed the launch digest** with their hand-written command, since the rewriter overrides it.
3. **Drain before a restart that really is needed.** Stop accepting new calls and let in-flight calls finish, with a bounded wait. Or hold new calls across the swap. Don't cancel 372 connections at once.
4. **Tell sessions why.** A chat whose tools vanish should get a reason, such as "MCP servers reloaded after an agent change; retry", so agents don't misreport a gateway crash.

## Repro

1. Open two or three chats and start a long-running MCP tool call in one of them, for example a tool that waits 60 s.
2. Write a new agent JSON into `~/.kiro/agents/` that declares any already-pooled server (for example `kirocrew-core`).
3. Within about 15 s the long call is cancelled, and every chat loses its tools until the daemon is back.
