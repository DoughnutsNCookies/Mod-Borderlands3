"""Unlimited Keys for Borderlands 3 (runs on the bl-sdk Python SDK).

When you have less than half of FULL golden or diamond keys, this gives you enough to have FULL
again, with the game's own function for adding them. The game keeps keys in the profile, which all
your characters share, so turning the mod off doesn't take them away.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import BoolOption, build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

CATEGORIES = "/Game/Gear/_Shared/_Design/InventoryCategories/"
FULL = 999
LOW = FULL // 2

CHECK_SECONDS = 1.0
# While a map loads you briefly have none, so wait for your real amount.
WAIT_AFTER_LOAD = 10.0

golden_keys = BoolOption(
    "Golden keys", True, description="For the golden chest on Sanctuary."
)
diamond_keys = BoolOption(
    "Diamond keys", True, description="For the diamond armory on Sanctuary."
)
KEYS = {"InventoryCategory_GoldenKey": golden_keys, "InventoryCategory_DiamondKey": diamond_keys}


class State:
    next_check: float = 0.0
    last_seen: dict[str, int] = {}


def top_up() -> None:
    pc = get_pc()
    character = pc and pc.PrimaryCharacter
    if not character or character.InventoryList is None:
        State.last_seen = {}
        return
    for name, option in KEYS.items():
        if not option.value:
            continue
        key = unrealsdk.find_object("InventoryCategoryData", f"{CATEGORIES}{name}.{name}")
        amount = character.InventoryList.GetCategoryItemQuantity(key)
        # Only act on an amount that has stayed the same since the last check.
        settled = amount == State.last_seen.get(name)
        State.last_seen[name] = amount
        if settled and amount < LOW:
            pc.ClientAddPremiumCurrency(FULL - amount, key)
            del State.last_seen[name]
            logging.info(f"[Unlimited Keys] {key.CategoryDisplayName}: had {amount}, added {FULL - amount}")


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        top_up()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Unlimited Keys] failed, trying again in a minute: {ex!r}")
        State.next_check = now + 60


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    State.next_check = time.monotonic() + WAIT_AFTER_LOAD
    State.last_seen = {}


build_mod()
