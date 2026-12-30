---
title: A chat on Trust asks for approvals on job wakes after another of the owner's chats sends it a message
labels: bug
declined: 2026-12-30, already fixed on upstream main (b5dcd7f831): a job wake takes the chat's Trust and YOLO (#56881, decision 2026-12-21), a queued send keeps its sender (#58797), and the owner's own Trust clears the mark (#56926). No issue needed. The fix is to update the fork.
---

## What

A chat set to Trust starts asking for approval on every tool call in a turn that a
background job's end starts, once any chat other than its creator has sent it a
message with `session_send`. Pressing Resume or Continue does the same. With many
chats messaging each other, nearly every chat ends up prompting.

Seen on a fork last synced with upstream on 2026-12-21.
