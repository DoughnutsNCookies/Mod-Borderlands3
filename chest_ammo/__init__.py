"""Chest Ammo for Borderlands 3 (runs on the bl-sdk Python SDK).

The game decides what's in a container when you open it, from lists where each kind of ammo has its
own odds. This raises the odds of the ammo for the weapon you're holding, or of the ammo you're
lowest on once that one is full. Some chests share a list with enemies, so where the map has one,
enemies drop more of that ammo too.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import unrealsdk
from mods_base import SliderOption, build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

BALANCE = "DA_InventoryBalance_Ammo_"
AMMO_TYPE = "AmmoType_"
CARRIED = "ResourcePool_Ammo_"
OTHER_NAMES = {"Sniper": "SniperRifle"}  # everything else has the same name in all three places
NOT_FOR_GUNS = {"Grenade"}  # can be the lowest for hours when you use two action skills instead

CHECK_SECONDS = 0.25
# Looking for the lists takes about 50 ms, so only do it when part of a map loads.
LOOK_AFTER_LOAD = (1.0, 8.0)


@dataclass
class Odds:
    """One kind of ammo in one list."""

    pool: WeakPointer
    index: int
    ammo: str
    normal: float


class State:
    next_check: float = 0.0
    look_at: list[float] = []
    parts_loaded: int = 0
    odds: list[Odds] = []
    applied: tuple[str | None, float] = (None, 1.0)


def log(message: str) -> None:
    logging.info(f"[Chest Ammo] {message}")


def held_ammo(pc: UObject) -> str | None:
    """The kind of ammo your weapon uses, or None if it doesn't use any."""
    weapon = pc.PrimaryCharacter.GetActiveWeapon(0)
    if weapon is None:
        return None
    part = weapon.GetUseModeComponentByClass(
        unrealsdk.find_class("WeaponAmmoComponent"), weapon.CurrentUseModeIndex
    )
    if part is None or part.AmmoTypeData is None:
        return None
    name = part.AmmoTypeData.Name.removeprefix(AMMO_TYPE)
    return OTHER_NAMES.get(name, name)


def carried_ammo(pc: UObject) -> dict[str, float]:
    """How full each kind of ammo is, from 0 to 1."""
    full = {}
    for pool in pc.PrimaryCharacter.ResourcePoolComponent.ResourcePools:
        data, most = pool.ResourcePoolData, pool.MaxValue.Value
        if data is not None and data.Name.startswith(CARRIED) and most > 0:
            name = data.Name.removeprefix(CARRIED)
            full[OTHER_NAMES.get(name, name)] = pool.CurrentValue / most
    return full


def wanted_ammo(held: str | None, carried: dict[str, float], in_chests: set[str]) -> str | None:
    """Your weapon's ammo, or the kind you're lowest on if you can't carry more of it."""
    if held is None or carried.get(held, 0) < 1:
        return held
    others = {a: full for a, full in carried.items() if a in in_chests - NOT_FOR_GUNS and full < 1}
    return min(others, key=others.get, default=held)


def ammo_in(pool: UObject) -> dict[int, str]:
    """The kinds of ammo in a list, by their place in it."""
    return {
        i: item.InventoryBalanceData.Name.removeprefix(BALANCE)
        for i, item in enumerate(pool.BalancedItems)
        if item.InventoryBalanceData is not None
        and item.InventoryBalanceData.Name.startswith(BALANCE)
    }


def container_pools() -> list[UObject]:
    """The lists that containers use, including lists inside other lists."""
    waiting = []
    for table in unrealsdk.find_all("LootableBalanceData", False):
        setups = list(table.DefaultLoot)
        for more in table.DefaultIncludedLootLists:
            setups += list(more.LootData) if more is not None else []
        waiting += [part.ItemPool for setup in setups for part in setup.ItemAttachments]
    found: dict[str, UObject] = {}
    while waiting:
        pool = waiting.pop()
        if pool is None or pool._path_name() in found:
            continue
        found[pool._path_name()] = pool
        waiting += [item.ItemPoolData for item in pool.BalancedItems]
    return list(found.values())


def restore() -> None:
    for odds in State.odds:
        pool = odds.pool()
        if pool is not None:
            pool.BalancedItems[odds.index].Weight.BaseValueScale = odds.normal
    State.applied = (None, 1.0)


def look() -> None:
    # Put them back first, so the raised odds aren't taken for the normal ones.
    restore()
    State.odds = []
    names = []
    for pool in container_pools():
        kinds = ammo_in(pool)
        if len(set(kinds.values())) < 2:
            continue  # nothing to choose between
        names.append(pool.Name)
        State.odds += [
            Odds(WeakPointer(pool), i, ammo, pool.BalancedItems[i].Weight.BaseValueScale)
            for i, ammo in kinds.items()
        ]
    log(f"lists: {', '.join(sorted(names)) or 'none'}")


def apply(ammo: str | None, times: float) -> None:
    if (ammo, times) == State.applied:
        return
    for odds in State.odds:
        pool = odds.pool()
        if pool is not None:
            scale = odds.normal * (times if odds.ammo == ammo else 1.0)
            pool.BalancedItems[odds.index].Weight.BaseValueScale = scale
    State.applied = (ammo, times)
    log(f"{ammo or 'no'} ammo favoured")


def update(now: float) -> None:
    pc = get_pc()
    if pc is None or pc.PrimaryCharacter is None:
        return
    parts = len(pc.Outer.Outer.Levels)
    if parts != State.parts_loaded:
        State.parts_loaded = parts
        State.look_at = [now + s for s in LOOK_AFTER_LOAD]
    if State.look_at and now >= State.look_at[0]:
        State.look_at = [t for t in State.look_at if t > now]
        look()
    in_chests = {odds.ammo for odds in State.odds}
    apply(wanted_ammo(held_ammo(pc), carried_ammo(pc), in_chests), more_likely.value)


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        update(now)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Chest Ammo] failed, trying again in a minute: {ex!r}")
        State.next_check = now + 60


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    State.parts_loaded = 0


more_likely = SliderOption(
    "Times more likely",
    20,
    1,
    100,
    1,
    True,
    description="How much more often a container has ammo for the weapon you're holding, or the ammo you're"
    " lowest on when that's full. 1 is normal.",
)


def on_enable() -> None:
    State.parts_loaded = 0


def on_disable() -> None:
    restore()


build_mod()
