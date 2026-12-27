---
title: A pull request monitor stops for good after about 45 seconds without network
labels: bug
issue: https://github.com/kirodotdev/KiroCrew/issues/60399
fork-evidence: tested fix at https://github.com/billygerhard/KiroCrew/commit/d7b1b27ab6 (evidence only; leave it out of the filed body)
related: kirodotdev/KiroCrew#59258 is a different cause (a failed wake turn, not a failed read); searched 2026-12-26, no existing report of this one
pr-candidate: yes, 68 lines added and 19 removed under src/ in one area, plus tests; Billy wants this fixed upstream
---

## What

A `monitor_watch` on a pull request ends as `blocked` / `provider_transient` when
three reads in a row fail. Retries start 15 seconds apart (`_MONITOR_RETRY_BACKOFF_SECS`),
so the reads that decide it are at 0, 15 and 45 seconds. A short network drop
therefore ends every monitor that polls during it, whatever its runtime budget. The
session is not woken, so the work waiting on the monitor silently stops.

Seen on one Mac that lost its network link for several minutes: three monitors in
three sessions stopped within four minutes, one of them armed for 48 hours. None
resumed when the network came back.

## Cause

In `monitoring/decision.py`:

- `_provider_error_decision` and `_supplemental_provider_error_decision` return
  `STOP_BLOCKED` when `consecutive_provider_errors + 1 >= max_provider_errors`, with no
  regard to how long the failures have lasted. The same applies to `RATE_LIMITED`,
  although a GitHub rate-limit window can last an hour.
- `monitor_budget_reason` compares the lifetime `provider_error_count`, which a good
  read never resets, so three separate blips over two days also end a monitor.
  `docs/monitoring.md` calls the limit "Consecutive provider errors".

`apply_also_wake_results` retires an `also_wake_on` extra as `unreadable` the same way.

## Steps

1. Arm `monitor_watch` on an open pull request with checks pending.
2. Turn the network off before the next probe, and back on two minutes after it.
3. The monitor shows `blocked`, `provider_transient`, provider errors 3, and never
   probes again.

## Expected

A provider that cannot be reached, or that is rate limiting, is retried with backoff
until it answers. The runtime budget still bounds the monitor. Errors that retrying
cannot fix (authentication, not found, setup) still stop it at once.

## Suggested fix

Record when the current failure streak began, and let `max_provider_errors` retire a
monitor on a retryable error only when the streak has also lasted a floor (6 hours
works well). Read the consecutive count, not the lifetime one, in
`monitor_budget_reason`. Do not retire an extra on a retryable error.
