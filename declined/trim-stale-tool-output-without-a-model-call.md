---
title: Option to drop stale tool output from a long session without a model call
labels: enhancement
declined: posted as a comment on the related open issue instead of a duplicate: https://github.com/kirodotdev/KiroCrew/issues/42170#issuecomment-7715892293
---

## What

Add a compaction strategy that removes old tool output from a session's history
and leaves everything else in place: the user's messages, the agent's replies and
the tool calls themselves. Each removed result is replaced by a short marker so
the agent knows the output existed and can run the tool again. No model is
called.

Today the only way Kiro Crew shrinks a long session is summarisation
(`session.autocompact_pct`, the idle trigger in `session_idle_compaction.py`),
which costs a model call each time and loses detail from the whole conversation,
not only from the bulky parts.

## Why

In long working sessions most of the context is not conversation. Measured over
the 53 largest sessions on one install (about 216M characters of message
content): tool results were 30% of the content, and 29 of those 30 points were
older than the last three user turns. Tool call inputs were another 12%. The
agent's own replies were 3%.

Every request re-reads the whole context, so that stale output is paid for on
every later request for as long as the session lives. Summarising to remove it
also throws away the user's earlier instructions, which is the part people want
kept.

Published results point the same way. "The Complexity Trap" (JetBrains Research,
arXiv 2508.21433) found that masking old tool observations did as well as LLM
summarisation on SWE-bench Verified, at slightly lower cost. Anthropic's API
ships the same idea as context editing (`clear_tool_uses_20250919`), which keeps
the most recent tool results and replaces older ones with a placeholder.

## Proposed behaviour

- A setting beside the existing auto-compact threshold: drop tool results older
  than N user turns (and optionally larger than a minimum size), keep the last N
  turns untouched.
- Run it from the existing idle trigger, when a session has been idle long enough
  that its provider-side prompt cache has expired anyway. Editing earlier history
  invalidates the cache from that point, so doing it mid-work costs a full
  re-cache; doing it after the cache is cold costs nothing extra.
- A manual command for one session ("trim now"), for when a large task has just
  finished.
- An exclude list for tools whose results must stay (for example answers to
  questions put to the user).
- Record each trim on the session (what was removed, size before and after) and
  keep it reversible.
- Where a backend offers its own server-side clearing (Anthropic's context
  editing), prefer passing that through over editing history locally.

## Backends

For backends where Kiro Crew holds or replays the history, this is a filter on
that history. For harness backends that keep their own transcript (Claude Code
through an ACP harness), Crew does not hold the history, so it needs either a
harness-level switch or a transcript rewrite while the session is idle. That
second case is the harder one and can follow the first.

## Not asked for

Changing the summarising compaction, its threshold or its defaults.
