"""DPS Tracker for Borderlands 3 (runs on the bl-sdk Python SDK).

Shows your damage per second above the XP bar. While you're fighting, it covers the last few seconds;
after that, it dims and shows the average of the whole fight. Damage from your action skills counts too.
"""

from __future__ import annotations

from typing import Any

import unrealsdk
from mods_base import SliderOption, build_mod, get_pc, hook
from unrealsdk import logging, make_struct
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from .meter import Meter

# The first one loaded is used. It's what the game's own subtitles look like.
FONTS = ("PosteramaText-Regular_Font", "RobotoDistanceField", "Roboto")
# Parts of the screen's height: between the subtitles and the "+XP" that pops up over the bar.
MIDDLE = 0.861
TEXT_SCALE = 1.7 / 2160
OUTLINE = 2 / 2160
UPDATE_SECONDS = 0.2  # often enough to follow, slow enough to read


class State:
    meter = Meter()
    font: WeakPointer = WeakPointer()
    text: str = "DPS 0"
    fighting: bool = False
    next_update: float = 0.0
    failed: bool = False


def fail(ex: Exception) -> None:
    if not State.failed:
        State.failed = True
        logging.error(f"[DPS Tracker] failed: {ex!r}")


def game_time(pc: UObject) -> float:
    """Stops while the game is paused."""
    return unrealsdk.find_class("GameplayStatics").ClassDefaultObject.GetTimeSeconds(pc)


def is_mine(attacker: UObject | None, pc: UObject) -> bool:
    if attacker is None:
        return False
    # Zane's clone and drone, for example, have their own controller, which names him.
    me = pc.PrimaryCharacter or pc.Pawn
    return attacker == pc or (me is not None and attacker.Instigator == me)


@hook("/Script/GbxGameSystemCore.DamageComponent:ReceiveAnyDamage", Type.POST)
def on_damage(obj: UObject, args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    try:
        pc = get_pc(possibly_loading=True)
        if pc is None or args.Damage <= 0 or not is_mine(args.InstigatedBy, pc):
            return
        target = obj.GetOwner()
        if target is not None and target in (pc.Pawn, pc.PrimaryCharacter):
            return
        State.meter.hit(game_time(pc), args.Damage, window.value)
    except Exception as ex:  # noqa: BLE001
        fail(ex)


def font() -> UObject | None:
    found = State.font()
    if found is None:
        loaded = {f.Name: f for f in unrealsdk.find_all("Font", False)}
        found = next((loaded[name] for name in FONTS if name in loaded), None)
        State.font = WeakPointer(found) if found is not None else WeakPointer()
    return found


def draw(hud: UObject) -> None:
    pc, canvas = get_pc(possibly_loading=True), hud.Canvas
    if pc is None or pc.Pawn is None or canvas is None or not hud.bShowHUD:
        return
    if pc.SpawnedZoneMap is not None and pc.SpawnedZoneMap.bEchoMenuOpen:
        return
    now = game_time(pc)
    if now >= State.next_update or now < State.next_update - 1:
        State.next_update = now + UPDATE_SECONDS
        dps, State.fighting = State.meter.read(now, window.value)
        State.text = f"DPS {dps:,.0f}"

    letters = font()
    if letters is None:
        return
    height = canvas.SizeY
    scale = TEXT_SCALE * height
    size = hud.GetTextSize(State.text, 0.0, 0.0, letters, scale)
    wide, tall = [value for value in size if isinstance(value, (int, float))][-2:]
    x, y = (canvas.SizeX - wide) / 2, height * MIDDLE - tall / 2
    strength = 1.0 if State.fighting else 0.55
    black = make_struct("LinearColor", R=0, G=0, B=0, A=strength)
    white = make_struct("LinearColor", R=1, G=1, B=1, A=strength)
    edge = max(OUTLINE * height, 1.0)
    for dx, dy in ((-edge, 0), (edge, 0), (0, -edge), (0, edge)):
        hud.DrawText(State.text, black, x + dx, y + dy, letters, scale, False)
    hud.DrawText(State.text, white, x, y, letters, scale, False)


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    try:
        draw(obj)
    except Exception as ex:  # noqa: BLE001
        fail(ex)


window = SliderOption(
    "Seconds to measure",
    5,
    2,
    15,
    1,
    True,
    description="How many of the last seconds the number covers while you're fighting. Fewer reacts faster.",
)

build_mod()
