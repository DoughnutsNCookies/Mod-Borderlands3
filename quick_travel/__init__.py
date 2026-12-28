"""Quick Travel for Borderlands 3 (runs on the bl-sdk Python SDK).

Travelling plays an effect on your character that takes 6.5 seconds however fast the game loads:
it locks the controls, shows a purple tunnel, moves you after 1.5 seconds, and gives the controls
back after 5.5. Arriving on another map plays it again.

This stops the effect from starting, and does the one part that matters: moving you. Real loading
screens, between maps, are not affected.
"""

from __future__ import annotations

import time
from typing import Any

from mods_base import build_mod, get_pc, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

EFFECT = "/Game/PlayerCharacters/_Shared/_Design/Travel/Action_TeleportEffects.Action_TeleportEffects_C"

# Long enough for the game to finish setting up the trip after the effect begins.
MOVE_AFTER = 0.25
EFFECT_SECONDS = 0.75
# Where the effect's own script continues after its first wait: if there is a trip to make, it
# moves the player. When arriving there isn't one, and it does nothing.
MOVE_STEP = 15

CHECK_SECONDS = 2.0


class State:
    effect: WeakPointer = WeakPointer()
    character: WeakPointer = WeakPointer()
    began: float = 0.0
    waiting: bool = False
    next_check: float = 0.0
    original_seconds: float | None = None


def log(message: str) -> None:
    logging.info(f"[Quick Travel] {message}")


def set_length(seconds: float | None) -> None:
    """Changes how long the effect lasts. None puts the game's own length back."""
    pc = get_pc(possibly_loading=True)
    # While driving, the pawn is the vehicle.
    character = pc and (getattr(pc, "PrimaryCharacter", None) or pc.Pawn)
    action = getattr(character, "TeleportAction", None)
    if action is None:  # no character yet
        return
    defaults = action.ClassDefaultObject
    if seconds is None:
        if State.original_seconds is not None:
            defaults.Duration = State.original_seconds
            State.original_seconds = None
    elif State.original_seconds is None or defaults.Duration > seconds:
        State.original_seconds = defaults.Duration
        defaults.Duration = seconds


def move() -> None:
    State.waiting = False
    effect, character = State.effect(), State.character()
    if effect is None or character is None:
        log("the character is gone, so there's nobody to move")
        return
    before = character.K2_GetActorLocation()
    effect.ExecuteUbergraph_Action_TeleportEffects(MOVE_STEP)
    after = character.K2_GetActorLocation()
    distance = ((after.X - before.X) ** 2 + (after.Y - before.Y) ** 2) ** 0.5
    log(f"moved {distance / 100:.0f} m, {time.monotonic() - State.began:.2f} s after it began")


@hook(f"{EFFECT}:OnBegin", Type.PRE)
def on_effect_begin(
    obj: UObject, args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    try:
        pc = get_pc(possibly_loading=True)
        character = args.Actor
        # In co-op, leave other players' effects alone.
        if pc is None or character is None or character.Controller not in (None, pc):
            return None
        obj.PlayerActor = character
        obj.PlayerController = pc
        State.effect, State.character = WeakPointer(obj), WeakPointer(character)
        State.began = time.monotonic()
        State.waiting = True
    except Exception as ex:  # noqa: BLE001
        # Without the block, the game plays its own effect and travel still works.
        logging.error(f"[Quick Travel] couldn't skip the effect: {ex!r}")
        State.waiting = False
        return None
    log("skipping the effect")
    return Block


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    try:
        if State.waiting and now >= State.began + MOVE_AFTER:
            move()
        if now >= State.next_check:
            State.next_check = now + CHECK_SECONDS
            set_length(EFFECT_SECONDS)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Quick Travel] failed: {ex!r}")
        State.next_check = now + 30


def on_disable() -> None:
    if State.waiting:
        move()
    set_length(None)


build_mod()
