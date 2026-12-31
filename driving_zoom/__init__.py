"""Driving Zoom for Borderlands 3 (runs on the bl-sdk Python SDK).

Zooms the minimap out while you're in a vehicle, and back in when you get out. On foot, hold Left Alt
and scroll to choose the zoom.

The minimap is drawn by a camera above a model of the map, so zooming out means pulling that camera
back. The game keeps the distance both on the camera's arm and in a settings object, so both are
changed together.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

import unrealsdk
from mods_base import SETTINGS_DIR, BoolOption, SliderOption, build_mod, get_pc, hook, keybind
from unrealsdk import logging, make_struct
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

VEHICLE_CHECK_SECONDS = 0.25
TRANSITION_SECONDS = 0.6
SCROLL_SECONDS = 0.15  # the same, for one notch of the mouse wheel
SAVE_AFTER_SECONDS = 2.0  # once you stop scrolling
HOLD_KEY = "LeftAlt"  # the game doesn't use it, and scrolling alone switches weapons
# One notch each. The biggest shows about as much as the big map does when it's zoomed out.
ON_FOOT = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 13.0, 16.0, 20.0)

# For trying other ways to zoom without restarting the game, e.g. {"method": "fov"}
TUNING_FILE = SETTINGS_DIR / "driving_zoom_tuning.json"
METHODS = ("distance", "fov", "scale")


class State:
    method: str = "distance"
    driving: bool = False
    zoom: float = 1.0  # what is applied now: 1 is the normal minimap
    next_check: float = 0.0
    last_frame: float = 0.0
    target: float = 1.0
    speed: float = 1.0  # zoom per second, to reach the target
    scrolled: bool = False
    save_at: float | None = None
    report_at: float | None = None
    # Values before the mod touched them, by object path and field.
    originals: dict[tuple[str, str], float] = {}


def log(message: str) -> None:
    logging.info(f"[Driving Zoom] {message}")


def is_vehicle(actor: UObject | None) -> bool:
    return actor is not None and actor.Class._inherits(unrealsdk.find_class("OakVehicle"))


def in_vehicle(pc: UObject) -> bool:
    """Driving, or sitting in any other seat."""
    pawn = pc.Pawn
    return pawn is not None and (is_vehicle(pawn) or is_vehicle(pawn.GetAttachParentActor()))


def levers(viewer: UObject, method: str) -> list[tuple[UObject, str]]:
    """The values that control the zoom, for each way of doing it."""
    settings = viewer.ZoneMapInputData
    if method == "fov":
        found = [(viewer.SceneCapture_MiniMap, "FOVAngle"), (settings, "MiniMap_FoV")]
    elif method == "scale":
        found = [(viewer, "MiniMapScale")]
    else:
        found = [(viewer.MinimapSpringArm, "TargetArmLength"), (settings, "MiniMap_Distance")]
    return [(obj, field) for obj, field in found if obj is not None]


def zoomed(original: float, zoom: float, method: str) -> float:
    if method == "fov":
        half = math.radians(original) / 2
        return min(math.degrees(2 * math.atan(math.tan(half) * zoom)), 170.0)
    return original / zoom if method == "scale" else original * zoom


def apply(viewer: UObject, zoom: float) -> None:
    for obj, field in levers(viewer, State.method):
        key = (obj._path_name(), field)
        original = State.originals.setdefault(key, getattr(obj, field))
        setattr(obj, field, zoomed(original, zoom, State.method))


def restore(viewer: UObject | None) -> None:
    """Put back every value that was changed."""
    if viewer is not None:
        for method in METHODS:
            for obj, field in levers(viewer, method):
                original = State.originals.get((obj._path_name(), field))
                if original is not None:
                    setattr(obj, field, original)
    State.zoom = State.target = 1.0


def current_viewer() -> UObject | None:
    pc = get_pc(possibly_loading=True)
    return None if pc is None else pc.SpawnedZoneMap


def read_tuning(viewer: UObject) -> None:
    try:
        method = json.loads(TUNING_FILE.read_text(encoding="utf-8")).get("method", "distance")
    except (OSError, ValueError):
        return
    if method in METHODS and method != State.method:
        restore(viewer)
        State.method = method
        log(f"zoom method is now {method}")


def values(viewer: UObject) -> str:
    return ", ".join(
        f"{field}={getattr(obj, field):.2f}"
        for method in METHODS
        for obj, field in levers(viewer, method)
    )


def update() -> None:
    now = time.monotonic()
    elapsed = min(now - State.last_frame, 0.1)
    State.last_frame = now

    if now >= State.next_check:
        State.next_check = now + VEHICLE_CHECK_SECONDS
        pc = get_pc(possibly_loading=True)
        driving = pc is not None and in_vehicle(pc)
        if driving != State.driving:
            State.driving = driving
            State.report_at = now + 2
            viewer = current_viewer()
            if viewer is not None:
                log(f"{'entered' if driving else 'left'} a vehicle: {values(viewer)}")

    if State.save_at is not None and now >= State.save_at:
        State.save_at = None
        foot_zoom.mod.save_settings()

    target = zoom_level.value if State.driving else foot_zoom.value
    if State.zoom == target == 1.0 and State.report_at is None:
        return
    viewer = current_viewer()
    if viewer is None:
        return

    if State.report_at is not None and now >= State.report_at:
        # Read before writing, to see whether the game put its own values back.
        State.report_at = None
        read_tuning(viewer)
        log(f"2 seconds later, zoom {State.zoom:.2f}: {values(viewer)}")

    if State.zoom != target:
        gap = target - State.zoom
        if target != State.target:
            State.target = target
            State.speed = abs(gap) / (SCROLL_SECONDS if State.scrolled else TRANSITION_SECONDS)
            State.scrolled = False
        step = elapsed * State.speed
        State.zoom = target if abs(gap) <= step else State.zoom + math.copysign(step, gap)
    apply(viewer, State.zoom)


def next_zoom(zoom: float, notches: int) -> float:
    """Where a notch of the wheel goes from here. The slider in the menu can be between two of them."""
    if notches > 0:
        return next((z for z in ON_FOOT if z > zoom + 0.01), ON_FOOT[-1])
    return next((z for z in reversed(ON_FOOT) if z < zoom - 0.01), ON_FOOT[0])


def scroll(notches: int) -> type[Block] | None:
    """Zooms the minimap, and keeps the wheel from also switching weapons when it did."""
    try:
        pc = get_pc(possibly_loading=True)
        if pc is None or pc.Pawn is None or in_vehicle(pc):
            return None
        if not scroll_alone.value and not pc.IsInputKeyDown(make_struct("Key", KeyName=HOLD_KEY)):
            return None
        zoom = next_zoom(foot_zoom.value, notches)
        if zoom != foot_zoom.value:
            foot_zoom.value = zoom
            State.scrolled = True
            State.save_at = time.monotonic() + SAVE_AFTER_SECONDS
        return Block
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Driving Zoom] couldn't zoom: {ex!r}")
        return None


@keybind("Zoom the minimap in", "MouseScrollUp", description="On foot, while holding Left Alt.")
def on_zoom_in() -> type[Block] | None:
    return scroll(-1)


@keybind("Zoom the minimap out", "MouseScrollDown", description="On foot, while holding Left Alt.")
def on_zoom_out() -> type[Block] | None:
    return scroll(1)


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    try:
        update()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Driving Zoom] failed, trying again in 10 seconds: {ex!r}")
        State.last_frame = State.next_check = time.monotonic() + 10
        State.driving = False
        State.zoom = State.target = 1.0
        State.report_at = None


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    State.driving = False
    State.report_at = None
    try:
        restore(current_viewer())
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Driving Zoom] couldn't reset the minimap: {ex!r}")


zoom_level = SliderOption(
    "Zoom out while driving",
    2.0,
    1.0,
    4.0,
    0.25,
    False,
    description="How much further the minimap shows while you're in a vehicle. 1 is the normal size.",
)


foot_zoom = SliderOption(
    "Zoom on foot",
    1.0,
    ON_FOOT[0],
    ON_FOOT[-1],
    0.25,
    False,
    description="How much the minimap shows on foot. Hold Left Alt and scroll to change it while playing.",
)
scroll_alone = BoolOption(
    "Zoom without holding Left Alt",
    False,
    description="Scrolling always zooms the minimap on foot, and no longer switches weapons.",
)


def on_disable() -> None:
    State.driving = False
    restore(current_viewer())


build_mod()
