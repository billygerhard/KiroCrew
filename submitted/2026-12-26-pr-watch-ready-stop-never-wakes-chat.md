---
title: monitor_watch wakes the session on green checks only when a review is required; otherwise it stops without a turn and alerts the user instead
labels: enhancement
issue: https://github.com/kirodotdev/KiroCrew/issues/60290
---

## What

A `monitor_watch` on a pull request treats "the checks finished green" in two
different ways, depending on whether the repository requires a review:

| Checks finish green on a head the watch already saw pending | Result |
|---|---|
| A review is required (`PENDING`, `review_required`) | the session is woken once |
| No review is required (`SUCCESS`, `review_ready`) | the watch stops, no turn is spent, and the user gets a notification |

In a repository with no required review, a session that ends its turn on a watch in
order to merge on green is therefore never told. The person gets "Pull request
monitor finished — review readiness reached" while the session that has to act stays
idle.

This is documented behavior, not a regression. `docs/monitoring.md` lists "Review-ready
success or terminal blocker" at 0 agent turns, and #42786, which added the wake for
#21070, names any wake on a `review_ready` reading as not a goal. This asks to
reconsider that for the case below.

Read on `main` at `de1c35eb4d`:

- `monitoring/pull_request.py`, `classify_pull_request_facts`: open, checks green and no
  review required returns `SUCCESS, "review_ready"`. `pull_request_waiting_conditions`
  (the `checks_settled` wake) covers only pull requests that are still `PENDING`.
- `monitoring/decision.py`, `decide_monitor`: a `SUCCESS` reading returns
  `WAKE_ACTIONABLE` if `observation.head_changed`, otherwise `STOP_SUCCESS`. So the
  same green result wakes the session when one probe sees the new head and the green
  checks together, and does not when an earlier probe saw that head pending. Which one
  happens depends on probe timing.
- `wake_on_terminal: true` does not cover it: `review_ready` becomes `RECORD_ONLY`, and
  the session is woken only after the pull request is merged or closed.

## Why

"Wait for CI, then merge" is a common reason to arm a watch, and with no required review
the green result is the event the session is waiting for. Two cases seen on 0.18.0:

- 2026-12-25: a watch ran 6013 s and stopped with `review_ready` and `wake_count: 0`.
  The session sat idle for about 10 hours, until a person woke it, and other work was
  waiting on that merge.
- 2026-12-26: a watch ran 4082 s over 34 probes and stopped with `outcome: success`,
  `stopped_reason: review_ready`, `wake_count: 0`, `agent_turns: 0`. The person got the
  notification and asked why they were alerted when the session was not.

The documented alternative, a finite legacy loop, spends a full agent turn on every
cycle, which is the cost structured monitors exist to avoid.

## Suggested change

1. When a watch that has seen a head pending reaches `review_ready` on that head, wake
   the session once, then stop. This matches the wake that review-required pull requests
   already get. If the zero-turn stop must stay the default, make it opt-in, for example
   `wake_on_ready`, in the same way as `wake_on_terminal`.
2. When the session was woken, send the "review readiness reached" notice as `passive`,
   like the "pull request merged" notice in `_notify_nudge_expired`
   (`slack/gateway_runtime/nudge_wiring.py`). Smart notification (#56995) hides this
   notice when it is turned on, but it is off by default and does not wake the session.

Tests: pending, pending, green on one head with no required review gives exactly one wake
and then a stop; a green reading that repeats does not wake again; arming on a pull
request that is already green keeps today's behavior.

## Related

- #21070 and #42786: the wake for pull requests that wait for review.
- #33446: `wake_on_terminal`.

No open issue or pull request for this was found on 2026-12-26.

## Environment

macOS (Darwin 27), Kiro Crew 0.18.0 from a source checkout, GitHub pull requests in
repositories with no required review.
