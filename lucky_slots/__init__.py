"""Lucky Slots for Borderlands 3 (runs on the bl-sdk Python SDK).

When you play a slot machine, it draws one prize from its table and then spins the reels to match.
This has it draw again, before the reels start, until the prize is a legendary. The machine still
does everything else itself, so the reels, the price and the loot are the game's own.
"""

from __future__ import annotations

import time
from typing import Any

from mods_base import build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

MACHINE = "/Game/InteractiveObjects/SlotMachine/_Shared/_Design/BPIO_SlotMachine.BPIO_SlotMachine_C"

BEST = "Legendary"
LOOT = 2  # the other kinds of prize are nothing, and a live grenade
# A legendary takes about 150 draws, which is around 10 ms.
MOST_DRAWS = 5000
MOST_SECONDS = 0.3


class State:
    drawing: bool = False
    reels_wanted: bool = False


def read_prize(machine: UObject) -> dict[str, Any]:
    """The game adds a number and an ID to the name of each part of a prize."""
    prize = machine.Prize
    return {p.Name.split("_")[0]: getattr(prize, p.Name) for p in prize._type._properties()}


def is_best(prize: dict[str, Any]) -> bool:
    pool = prize["PrizeItemPool"]
    return int(prize["PrizeType"]) == LOOT and pool is not None and BEST in pool.Name


def draw_best(machine: UObject) -> None:
    started = time.perf_counter()
    draws = 0
    State.drawing, State.reels_wanted = True, False
    try:
        while True:
            machine.Play_GetResults()
            draws += 1
            prize = read_prize(machine)
            if is_best(prize):
                break
            if draws >= MOST_DRAWS or time.perf_counter() - started > MOST_SECONDS:
                # Such as a mission's own table. Any loot is better than nothing or a grenade.
                if int(prize["PrizeType"]) == LOOT or draws >= MOST_DRAWS:
                    break
    finally:
        State.drawing = False
    if State.reels_wanted:
        machine.OnRep_Prize()
    pool = prize["PrizeItemPool"]
    logging.info(f"[Lucky Slots] {pool.Name if pool else 'nothing'} after {draws} draws")


@hook(f"{MACHINE}:Play_GetResults", Type.PRE)
def on_draw(
    obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    if State.drawing:
        return None
    try:
        draw_best(obj)
    except Exception as ex:  # noqa: BLE001
        # Let the machine draw a normal prize.
        logging.error(f"[Lucky Slots] couldn't pick a prize: {ex!r}")
        return None
    return Block


@hook(f"{MACHINE}:OnRep_Prize", Type.PRE)
def on_reels_start(
    _obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    """Drawing a prize also starts the reels, so hold them until the last draw."""
    if not State.drawing:
        return None
    State.reels_wanted = True
    return Block


build_mod()
