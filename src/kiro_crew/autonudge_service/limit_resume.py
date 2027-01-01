"""Resuming a loop that stood down on a spent usage limit, once the limit is over.

A cycle that meets a spent usage limit stands its loop down at once
(``timers.notify_cycle_failed``). The chat comes back by itself, on another account or
after the reset, but nothing brought its loop back, so a conductor's patrol stayed off
while its workers reported to nobody (billygerhard/kirocrew-apps#711).

The evidence that the limit is over is a turn that LANDS on the chat, whoever sent it,
so the resume hangs on ``timers.notify_cycle_landed`` and polls nothing. Only a loop that
stopped for this one cause comes back: ``failed_on_spent_limit`` is written with the charge
that stopped it, and a pause, a finish, a revival or any other stop clears it or changes
the reason beside it. It is not a fresh run: the cycle count and the time budget carry on.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

from kiro_crew.autonudge_service.model import CONSECUTIVE_FAILURE_REASON, NudgeLoop
from kiro_crew.config.paths import data_home

if TYPE_CHECKING:
    from kiro_crew.autonudge import AutoNudgeService

logger = logging.getLogger("kiro_crew.autonudge")


def stood_down_on_spent_limit(loop: NudgeLoop) -> bool:
    """Whether *loop* is stopped, and a spent usage limit is what stopped it."""
    return (
        not loop.active
        and loop.stopped_reason == CONSECUTIVE_FAILURE_REASON
        and loop.failed_on_spent_limit is True
    )


def auto_resume_on() -> bool:
    """The owner's "bring chats back after a limit" switch, on the Claude Usage page.

    The seat failover reads the same file with the same rule: off only when it says so, on
    when it is missing or unreadable. Blocking read; call it off the event loop.
    """
    path = data_home() / "crons" / "state" / "seat_auto_resume.json"
    try:
        flags = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    return not (isinstance(flags, dict) and flags.get("autoResume") is False)


def resume_soon(svc: AutoNudgeService, loop: NudgeLoop) -> None:
    """Resume *loop* in the background if a spent limit stopped it. Never raises.

    Synchronous, for the turn-completion path. The decision is taken again on the live row
    under the service's lock (``precondition``), so a pause that lands first wins.
    """
    if not stood_down_on_spent_limit(loop):
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    task = asyncio.ensure_future(_resume(svc, loop.id))
    svc._inflight_adds.add(task)

    def _finish(done: asyncio.Task[None]) -> None:
        svc._inflight_adds.discard(done)
        if not done.cancelled() and done.exception() is not None:
            logger.warning(
                "AutoNudge: loop %s was not resumed after its usage limit",
                loop.id,
                exc_info=done.exception(),
            )

    task.add_done_callback(_finish)


async def _resume(svc: AutoNudgeService, loop_id: str) -> None:
    if not await asyncio.to_thread(auto_resume_on):
        logger.info(
            "AutoNudge: loop %s stays stopped: a turn landed after its usage limit, but "
            "bringing chats back is switched off",
            loop_id,
        )
        return
    resumed = await svc.update(loop_id, active=True, precondition=stood_down_on_spent_limit)
    if resumed is not None and resumed.active:
        logger.info(
            "AutoNudge: loop %s resumed: a turn landed after the usage limit that stopped it",
            loop_id,
        )
