"""Critical Text for Borderlands 3 (runs on the bl-sdk Python SDK).

The damage numbers are one particle effect, with a part each for the number and for the words
"CRITICAL", "RESIST" and "IMMUNE". This changes how big the words are drawn. All three words share one
size in the game, so they change together. Hits that have already popped up keep the size they started
with.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import SliderOption, build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

EFFECT = "/Game/Common/Effects/Systems/UI/PS_Damage_Numbers.PS_Damage_Numbers"
WORD = "M_FX_Critical"  # the material with the word on it. Its size is also the other words'.
SIZE_PARAMETER = "NumberSize"
# The game's own sizes, for its smallest and its biggest hits.
SMALLEST, BIGGEST = 1.0, 2.5
CHECK_SECONDS = 1.0

size = SliderOption(
    "Size",
    50,
    0,
    100,
    5,
    True,
    description="How big the word CRITICAL is, as a percentage of the game's own size. 0 hides it."
    " RESIST and IMMUNE change with it, because the game has one size for all three.",
)


class State:
    next_check: float = 0.0


def set_size(percent: float) -> None:
    try:
        effect = unrealsdk.find_object("ParticleSystem", EFFECT)
    except ValueError:
        return  # not loaded yet
    for emitter in effect.Emitters:
        for level in emitter.LODLevels:
            material = level.RequiredModule.Material
            if material is None or material.Name != WORD:
                continue
            for module in level.Modules:
                if module.Class.Name != "ParticleModuleSizeScale":
                    continue
                scale = module.SizeScale.Distribution
                # The other one makes it pop as it appears.
                if scale is None or getattr(scale, "ParameterName", None) != SIZE_PARAMETER:
                    continue
                for output, normal in ((scale.MinOutput, SMALLEST), (scale.MaxOutput, BIGGEST)):
                    wanted = normal * percent / 100
                    if abs(output.Y - wanted) > 0.001:
                        output.X = output.Y = output.Z = wanted
                        logging.info(f"[Critical Text] {normal} is now {wanted:.2f}")


# Checked all the time, so that it's right after a new map, and as soon as the slider moves.
@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        set_size(size.value)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Critical Text] failed, trying again in 10 seconds: {ex!r}")
        State.next_check = now + 10


def on_disable() -> None:
    set_size(100)


build_mod()
