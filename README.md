# Upstream issue queue

Issue drafts for [kirodotdev/KiroCrew](https://github.com/kirodotdev/KiroCrew), written
on the Mac mini (which can't file or search upstream because of SSO) and reviewed and
filed from a machine that can.

## Layout

- `pending/` — drafts waiting for review. One markdown file per issue.
- `submitted/` — drafts that were filed upstream. The reviewer moves them here and adds
  an `issue:` line to the front matter with the upstream URL.
- `declined/` — drafts that were not filed: already fixed on main, already reported, or
  not a bug. The reviewer moves them here and adds a `declined:` line saying why.

## Draft format

```markdown
---
title: Short issue title
labels: bug            # comma-separated, existing labels only; may be empty
---

## What
...
```

Everything after the closing `---` is the issue body.

## Review

Nothing on this branch files anything by itself. Drafts are reviewed by hand (or by an
agent on a machine with upstream access) before they go anywhere. For each draft the
reviewer:

1. Checks the claim against current upstream `main`: is the code path still as
   described, or did a later change fix or move it?
2. Searches upstream issues and PRs for an existing report. A related open issue
   gets a comment instead of a duplicate.
3. Decides: file it as written, fold it into another draft, send the fix as a PR
   (when the fork already carries a small, tested fix), or decline it.
4. Moves the file to `submitted/` or `declined/` with the outcome in the front matter,
   then commits and pushes to this branch.

## When to propose a PR instead of only filing

File the issue first, always. The review never opens a PR by itself. If every one
of the checks below holds, send Billy a message (send_message) after filing that
gives the issue link, a one-line description of the fix, its rough size, and asks:
"PR it, or wait for maintainers?" Then stop. Billy answers from a chat, and only
that chat opens the PR. If any one check fails, file the issue and stop without
asking:

- The issue is tier T1, or it is the issue this review just filed and it has no
  tier yet. Never T3/T4 or parked.
- No one else has a PR or an assignee on it.
- The fix is under about 100 changed lines, in one area, plus its tests.
- It touches no security, hooks, trust, sandbox or path-policy code (those need a
  maintainer's Sensitive Change Review).
- It changes no UI (those need screenshot evidence).
- It needs no RFC or design decision.
- Fewer than 2 PRs opened from this queue are still open.

Exit rule for an open PR: if it has not merged 7 days after opening, or a review
lane blocks it twice on the same code, close the PR with a one-line comment and
leave the issue for maintainers. Fix findings by changing the code; never add
hardening beyond the bug to satisfy a reviewer.

A fix on the fork is a quick unblock, not a design. A draft may link the commit as
evidence that the problem is real, but the reviewer writes any upstream fix from scratch
against upstream `main` and leaves the fork commit out of the filed issue body.
