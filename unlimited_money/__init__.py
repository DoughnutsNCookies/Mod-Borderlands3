"""Unlimited Money for Borderlands 3 (runs on the bl-sdk Python SDK).

When you have less than half of FULL, this gives you enough to have FULL again, with the game's own
function for adding currency. It's saved with your character like any other money, so turning the
mod off doesn't take it away.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

MONEY = "/Game/Gear/_Shared/_Design/InventoryCategories/InventoryCategory_Money.InventoryCategory_Money"
FULL = 100_000_000
LOW = FULL // 2

CHECK_SECONDS = 1.0
# While a map loads you briefly have none, so wait for your real amount.
WAIT_AFTER_LOAD = 10.0


class State:
    next_check: float = 0.0
    last_seen: int | None = None


def top_up() -> None:
    pc = get_pc()
    character = pc and pc.PrimaryCharacter
    if not character or character.InventoryList is None:
        State.last_seen = None
        return
    money = unrealsdk.find_object("InventoryCategoryData", MONEY)
    amount = character.InventoryList.GetCategoryItemQuantity(money)
    # Only act on an amount that has stayed the same since the last check.
    settled, State.last_seen = amount == State.last_seen, amount
    if not settled or amount >= LOW:
        return
    pc.ServerAddCurrency(FULL - amount, money)
    State.last_seen = None
    logging.info(f"[Unlimited Money] had {amount}, added {FULL - amount}")


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        top_up()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Unlimited Money] failed, trying again in a minute: {ex!r}")
        State.next_check = now + 60


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    State.next_check = time.monotonic() + WAIT_AFTER_LOAD
    State.last_seen = None


build_mod()
