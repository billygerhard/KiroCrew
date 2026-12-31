"""A chat's own backend pick, as its Side Chat runs on it.

The pick decides the side turn's tool posture and allocates its session, read once
per turn so the two never disagree.
"""

from __future__ import annotations

from typing import Any


def side_pick(slot: Any) -> dict[str, Any]:
    """The allocation keywords of *slot*'s own backend pick; empty when it has none."""
    # Deferred: chat_runner imports this package's modules at load.
    from kiro_crew.dashboard.chat_runner import slot_backend_override

    return slot_backend_override(slot)


def side_backend_for(slot: Any, cfg: Any, picked: dict[str, Any]) -> str:
    """The backend a side turn of *slot* runs on: its pick, else the configured default.

    Through the same governance gate the session's own allocation crosses, so a
    pick policy disallows decides no posture.
    """
    if not picked:
        return cfg.agent.acp_backend
    from kiro_crew.dashboard.chat_runner import slot_backend

    return slot_backend(slot, cfg.agent.member_acp_backend, cfg.agent.acp_backend, picked=picked)


def bind_pick(binding: tuple[str, str, str], picked: dict[str, Any]) -> tuple[str, str, str]:
    """*binding* with the pick in it: a picked backend is part of what was spawned."""
    if not picked:
        return binding
    return (binding[0], binding[1], f"{binding[2]}|backend={picked['backend_override']}")
