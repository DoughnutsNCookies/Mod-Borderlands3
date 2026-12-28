"""Unlimited Boost for Borderlands 3 (runs on the bl-sdk Python SDK).

Every vehicle has a tank of boost fuel, whichever booster is fitted. This keeps the tank full in the
vehicle you're in. Other vehicles, such as enemies', are left alone.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

REFILL_SECONDS = 0.1


class State:
    next_refill: float = 0.0
    vehicle: str = ""


def current_vehicle() -> UObject | None:
    """The vehicle you're driving, or riding in."""
    pc = get_pc(possibly_loading=True)
    pawn = pc and pc.Pawn
    if not pawn:
        return None
    vehicle_class = unrealsdk.find_class("OakVehicle")
    for actor in (pawn, pawn.GetAttachParentActor()):
        if actor is not None and actor.Class._inherits(vehicle_class):
            return actor
    return None


def refill() -> None:
    vehicle = current_vehicle()
    boost = vehicle and vehicle.BoostComponent
    if not boost:
        State.vehicle = ""
        return
    tank = boost.BoostPool
    pools = tank.PoolManager.ResourcePools if tank.PoolManager else ()
    if not 0 <= tank.PoolIndexInManager < len(pools):
        return  # the vehicle is still being set up
    pool = pools[tank.PoolIndexInManager]
    full = pool.MaxValue.Value
    if vehicle.Name != State.vehicle:
        State.vehicle = vehicle.Name
        logging.info(f"[Unlimited Boost] {vehicle.Class.Name}: tank of {full:.0f}")
    if pool.CurrentValue < full:
        # Written directly, because the game's SetResourcePoolValue has no effect from a mod.
        pool.CurrentValue = full


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_refill:
        return
    State.next_refill = now + REFILL_SECONDS
    try:
        refill()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Unlimited Boost] failed, trying again in 10 seconds: {ex!r}")
        State.next_refill = now + 10


build_mod()
