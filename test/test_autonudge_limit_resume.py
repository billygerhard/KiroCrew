"""A loop that a spent usage limit stopped comes back when a turn next lands on its chat.

The stand-down is ``test_autonudge_cycle_failures.py``'s. This file pins the way back
(billygerhard/kirocrew-apps#711): what resumes, and everything that must stay stopped.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from kiro_crew import autonudge as _an
from kiro_crew.autonudge import CONSECUTIVE_FAILURE_REASON, AutoNudgeService, NudgeLoop
from kiro_crew.autonudge_service import limit_resume

SLOT = "chat-1-711"


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("KIROCREW_AUTONUDGE", "1")


@pytest.fixture(autouse=True)
def _home(monkeypatch, tmp_path):
    """The switch is read from here, never from the Mac running the tests."""
    monkeypatch.setattr(limit_resume, "data_home", lambda: tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def _no_published_service_outlives_the_test():
    yield
    svc = _an.get_instance()
    if svc is not None:
        for task in list(svc._inflight_adds):
            task.cancel()
        svc.stop()
    _an._INSTANCE = None


@pytest.fixture
def store_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("autonudge-limit-resume")


def _switch(home, value) -> None:
    path = home / "crons" / "state" / "seat_auto_resume.json"
    path.parent.mkdir(parents=True)
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")


async def _settle(svc: AutoNudgeService) -> None:
    """Let every detached write and resume finish."""
    while svc._inflight_adds:
        await asyncio.gather(*list(svc._inflight_adds), return_exceptions=True)


async def _close(svc: AutoNudgeService) -> None:
    await _settle(svc)
    timers = list(svc._timers.values())
    svc.stop()
    await asyncio.gather(*timers, return_exceptions=True)
    _an._INSTANCE = None


async def _fail(svc: AutoNudgeService, loop: NudgeLoop, *, spent_limit: bool) -> None:
    await svc.notify_cycle_failed(
        SLOT,
        loop_id=loop.id,
        expected_generation=svc._loops[loop.id].config_generation,
        spent_limit=spent_limit,
    )


async def _tick(svc: AutoNudgeService, loop: NudgeLoop) -> None:
    svc._cancel_timer(loop.id)
    await svc._timer(svc._loops[loop.id], delay=0)


async def _stopped_by(svc: AutoNudgeService, *charges: bool, **kwargs) -> NudgeLoop:
    """A loop stood down by *charges*, each True for a spent limit."""
    await svc.start()
    loop = await svc.add(slot_key=SLOT, message="patrol", idle_secs=600, **kwargs)
    for spent_limit in charges:
        await _fail(svc, loop, spent_limit=spent_limit)
    await _tick(svc, loop)
    live = svc._loops[loop.id]
    assert (live.active, live.stopped_reason) == (False, CONSECUTIVE_FAILURE_REASON)
    return live


async def _land(svc: AutoNudgeService) -> None:
    svc.notify_cycle_landed(SLOT)
    await _settle(svc)


@pytest.mark.asyncio
async def test_a_landed_turn_resumes_a_loop_a_spent_limit_stopped(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True, max_cycles=24)
    svc._loops[loop.id].cycle_count = 7
    generation = loop.config_generation

    await _land(svc)

    live = svc._loops[loop.id]
    assert (live.active, live.stopped_reason) == (True, "")
    assert (live.consecutive_failed_cycles, live.failed_on_spent_limit) == (0, False)
    assert live.cycle_count == 7, "a resume, not a fresh allowance"
    assert live.config_generation == generation + 1, "a late fault of the old run is stale"
    assert not svc._timers[loop.id].done(), "its countdown runs again"
    await _close(svc)


@pytest.mark.asyncio
async def test_a_limit_that_ends_a_streak_of_other_faults_still_resumes(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, False, False, True)
    await _land(svc)
    assert svc._loops[loop.id].active is True
    await _close(svc)


@pytest.mark.asyncio
async def test_a_loop_stopped_by_other_faults_stays_stopped(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, False, False, False, False, False)
    await _land(svc)
    live = svc._loops[loop.id]
    assert (live.active, live.stopped_reason) == (False, CONSECUTIVE_FAILURE_REASON)
    await _close(svc)


@pytest.mark.asyncio
async def test_a_loop_a_person_paused_stays_paused(store_dir):
    """Before the stop, after it, and in the moment before the resume takes the lock."""
    svc = AutoNudgeService(base_dir=store_dir)
    await svc.start()
    loop = await svc.add(slot_key=SLOT, message="patrol", idle_secs=600)
    await _fail(svc, loop, spent_limit=True)
    await svc.update(loop.id, active=False)
    await _land(svc)
    assert (svc._loops[loop.id].active, svc._loops[loop.id].stopped_reason) == (False, "manual")
    await _close(svc)

    svc = AutoNudgeService(base_dir=store_dir / "after")
    loop = await _stopped_by(svc, True)
    await svc.update(loop.id, active=False)
    await _land(svc)
    assert svc._loops[loop.id].active is False
    assert svc._loops[loop.id].stopped_reason == CONSECUTIVE_FAILURE_REASON, "why it stopped"
    await _close(svc)

    svc = AutoNudgeService(base_dir=store_dir / "race")
    loop = await _stopped_by(svc, True)
    async with svc._lock:
        svc.notify_cycle_landed(SLOT)
        await asyncio.sleep(0.05)
        svc._loops[loop.id].failed_on_spent_limit = False  # what the pause writes
    await _settle(svc)
    assert svc._loops[loop.id].active is False
    await _close(svc)


@pytest.mark.parametrize(
    "reason", ["cycle_cap", "runtime_budget", "stop_sentinel", "manual", "stop_directive"]
)
@pytest.mark.asyncio
async def test_a_finished_or_otherwise_stopped_loop_stays_stopped(store_dir, reason):
    """Even with a leftover mark: the reason beside it decides."""
    svc = AutoNudgeService(base_dir=store_dir)
    await svc.start()
    loop = await svc.add(slot_key=SLOT, message="patrol", idle_secs=600)
    await svc.update(loop.id, active=False, stopped_reason=reason)
    svc._loops[loop.id].failed_on_spent_limit = True
    await _land(svc)
    assert (svc._loops[loop.id].active, svc._loops[loop.id].stopped_reason) == (False, reason)
    await _close(svc)


@pytest.mark.parametrize(
    ("switch", "resumes"),
    [
        ({"autoResume": False}, False),
        ({"autoResume": True, "kiro": False}, True),
        ({}, True),
        ("not json", True),
        ([], True),
        (None, True),
    ],
)
@pytest.mark.asyncio
async def test_the_owner_s_switch_decides(store_dir, _home, switch, resumes):
    """The seat failover's rule for the same file: off only when it says so."""
    if switch is not None:
        _switch(_home, switch)
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True)
    await _land(svc)
    assert svc._loops[loop.id].active is resumes
    if not resumes:
        assert svc._loops[loop.id].failed_on_spent_limit is True, "a later turn may resume it"
    await _close(svc)


@pytest.mark.asyncio
async def test_it_resumes_after_a_gateway_restart(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True)
    await _close(svc)

    reloaded = AutoNudgeService(base_dir=store_dir)
    await reloaded.start()
    assert reloaded._loops[loop.id].active is False
    await _land(reloaded)
    assert reloaded._loops[loop.id].active is True
    await _close(reloaded)


@pytest.mark.parametrize("stored", ["true", 1, [True], None])
@pytest.mark.asyncio
async def test_a_malformed_stored_mark_resumes_nothing(store_dir, stored):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, False, False, False, False, False)
    await _close(svc)
    path = store_dir / "autonudge.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["loops"][0]["failed_on_spent_limit"] = stored
    path.write_text(json.dumps(raw), encoding="utf-8")

    reloaded = AutoNudgeService(base_dir=store_dir)
    await reloaded.start()
    await _land(reloaded)
    if loop.id in reloaded._loops:
        assert reloaded._loops[loop.id].active is False
    await _close(reloaded)


@pytest.mark.asyncio
async def test_a_spent_cycle_cap_still_ends_the_resumed_loop(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True, max_cycles=3)
    svc._loops[loop.id].cycle_count = 3
    await _land(svc)
    await _tick(svc, loop)
    assert svc._loops[loop.id].stopped_reason == "cycle_cap"
    await _land(svc)
    assert svc._loops[loop.id].active is False
    await _close(svc)


@pytest.mark.asyncio
async def test_two_turns_landing_together_resume_it_once(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True)
    generation = loop.config_generation
    svc.notify_cycle_landed(SLOT)
    svc.notify_cycle_landed(SLOT)
    await _settle(svc)
    assert svc._loops[loop.id].active is True
    assert svc._loops[loop.id].config_generation == generation + 1
    await _close(svc)


@pytest.mark.asyncio
async def test_a_turn_on_another_chat_resumes_nothing(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    loop = await _stopped_by(svc, True)
    svc.notify_cycle_landed("chat-2-711")
    await _settle(svc)
    assert svc._loops[loop.id].active is False
    await _close(svc)


def test_a_landed_turn_with_no_event_loop_raises_nothing(store_dir):
    svc = AutoNudgeService(base_dir=store_dir)
    svc._loops["x"] = NudgeLoop(
        id="x",
        slot_key=SLOT,
        message="patrol",
        active=False,
        stopped_reason=CONSECUTIVE_FAILURE_REASON,
        failed_on_spent_limit=True,
    )
    svc.notify_cycle_landed(SLOT)
    assert svc._loops["x"].active is False
