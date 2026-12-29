"""Tougher Enemies for Borderlands 3 (runs on the bl-sdk Python SDK).

Every health bar an enemy can have (flesh, shield, armour and so on) starts from one of five shared
pools, and each pool has its own scale, normally 1. This raises that scale, so enemies and bosses
appear with more health. Players, and Zane's clone and barrier, have pools of their own.

Health is worked out when an enemy appears. A change reaches the ones that appear after it.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import SpinnerOption, build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

POOLS = tuple(
    f"/Game/GameData/ResourcePools/ResourcePool_AI_Health_{n}.ResourcePool_AI_Health_{n}"
    for n in ("01_Primary", "02_Secondary", "03_Tertiary", "04_Quaternary", "05_Quinary")
)
NORMAL = 1.0
CHOICES = ("2x", "3x", "5x", "10x", "15x", "20x", "30x")
CHECK_SECONDS = 1.0


class State:
    next_check: float = 0.0
    pools: dict[str, WeakPointer] = {}


def pool(path: str) -> UObject | None:
    """The pool, or None if the game hasn't loaded it."""
    known = State.pools.get(path)
    found = known() if known is not None else None
    if found is None:
        try:
            found = unrealsdk.find_object("GameResourcePoolData", path)
        except ValueError:
            return None
        State.pools[path] = WeakPointer(found)
    return found


def set_scale(scale: float) -> None:
    changed = 0
    for path in POOLS:
        found = pool(path)
        if found is not None and found.BaseMaxValue.BaseValueScale != scale:
            found.BaseMaxValue.BaseValueScale = scale
            changed += 1
    if changed:
        logging.info(f"[Tougher Enemies] enemy health x{scale:g} ({changed} pools)")


def times(choice: str) -> float:
    return float(choice.removesuffix("x"))


# The game can load a fresh copy of a pool, for example on another map, so this keeps checking.
@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        set_scale(times(health.value))
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Tougher Enemies] failed, trying again in 10 seconds: {ex!r}")
        State.next_check = now + 10


health = SpinnerOption(
    "Enemy health",
    "10x",
    list(CHOICES),
    True,
    description="How much health enemies and bosses have, compared with normal. It counts for enemies that"
    " appear after you change it. Turn the mod off for normal health.",
)


def on_enable() -> None:
    State.next_check = 0.0


def on_disable() -> None:
    set_scale(NORMAL)


build_mod()
