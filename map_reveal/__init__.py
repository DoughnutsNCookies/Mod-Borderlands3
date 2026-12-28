"""Map Reveal for Borderlands 3 (runs on the bl-sdk Python SDK).

On every map load:
- clears the map fog, by making the reveal radius cover the whole map
- shows crew challenges and Eridian writings, by widening their detection range
- unlocks the map's fast travel stations

It also makes the big map open zoomed out.

The fog values come from Novenic's "Map Defogger", and the challenge approach from Apocalyptech's
"Always Visible Challenge Icons" (both in BLCM/bl3mods, CC BY-SA 4.0).
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

import unrealsdk
from mods_base import BoolOption, SliderOption, build_mod, get_pc, hook, keybind
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

ZONE_MAP_GLOBALS = "/Game/GameData/ZoneMap/ZoneMapGlobals.ZoneMapGlobals"
FOG_FIELDS = (
    "PlayerUnfogRadius",
    "VehicleUnfogRadius",
    "DefaultUnfogHeight",
    "DefaultVehicleUnfogHeight",
)
FOG_VALUE = 999999999999.9

ZONE_MAP = "/Game/InteractiveObjects/GameSystemMachines/ZoneMap/Design/BP_ZoneMap.BP_ZoneMap_C"

CHALLENGE_RADIUS = 300000.0
CHALLENGE_HALF_HEIGHT = 100000.0

# Parts of a map stream in after it first loads, so look again a few times.
PASS_DELAYS = (3.0, 10.0, 25.0)

original_fog: dict[str, float] = {}
original_zoom: list[float] = []
pending_passes: list[float] = []
seen_tickers: set[str] = set()


def log(message: str) -> None:
    logging.info(f"[Map Reveal] {message}")


def in_level(obj: UObject) -> bool:
    """True for an object placed in a map, false for class defaults and templates."""
    path = obj._path_name()
    return "PersistentLevel" in path and "Default__" not in path


def clear_fog() -> None:
    try:
        zone_map = unrealsdk.find_object("ZoneMapGlobalsData", ZONE_MAP_GLOBALS)
    except ValueError:
        log("fog: map settings not loaded yet")
        return
    for field in FOG_FIELDS:
        original_fog.setdefault(field, getattr(zone_map, field))
        setattr(zone_map, field, FOG_VALUE)


def restore_fog() -> None:
    if not original_fog:
        return
    try:
        zone_map = unrealsdk.find_object("ZoneMapGlobalsData", ZONE_MAP_GLOBALS)
    except ValueError:
        return
    for field, value in original_fog.items():
        setattr(zone_map, field, value)
    original_fog.clear()


def reveal_challenges() -> None:
    found: Counter[str] = Counter()
    for component in unrealsdk.find_all("ChallengeLevelActorComponent", exact=False):
        if not in_level(component):
            continue
        component.DetectionRadius = CHALLENGE_RADIUS
        component.DetectionHalfHeight = CHALLENGE_HALF_HEIGHT
        component.bWorldAreaRadius = True
        found[component.Class.Name] += 1
    log(f"challenges: {dict(found)}")


def discover_stations() -> None:
    active: set[str] = set()
    for tracker in unrealsdk.find_all("TravelStationTracker", exact=False):
        if in_level(tracker):
            active.update(
                entry.FastTravelData._path_name()
                for entry in tracker.ActiveFastTravelStations
                if entry.FastTravelData is not None
            )
    total = 0
    new: list[str] = []
    for station in unrealsdk.find_all("FastTravelStationComponent", exact=False):
        if not in_level(station) or station.FastTravelData is None:
            continue
        total += 1
        if station.FastTravelData._path_name() in active:
            continue
        result = station.ActivateFastTravel()
        new.append(f"{station.FastTravelData.Name}={result}")
    log(f"fast travel: {total} on this map, newly activated {new}")


def reveal() -> None:
    """Run every enabled step. One step failing doesn't stop the others."""
    pc = get_pc(possibly_loading=True)
    if pc is None or pc.Pawn is None or "MenuMap" in pc._path_name():
        log("no character in a map, skipping")
        return
    log(f"revealing {pc._path_name().split('.')[0]}")

    steps: list[tuple[str, Any]] = []
    if show_fog_cleared.value:
        steps.append(("fog", clear_fog))
    if show_challenges.value:
        steps.append(("challenges", reveal_challenges))
    if unlock_stations.value:
        steps.append(("fast travel", discover_stations))
    for name, step in steps:
        started = time.perf_counter()
        try:
            step()
        except Exception as ex:  # noqa: BLE001
            logging.error(f"[Map Reveal] {name} failed: {ex!r}")
        else:
            log(f"{name} took {(time.perf_counter() - started) * 1000:.0f} ms")


def tick(source: str) -> None:
    if source not in seen_tickers:
        seen_tickers.add(source)
        log(f"timer source active: {source}")
    if pending_passes and time.monotonic() >= pending_passes[0]:
        pending_passes.pop(0)
        reveal()


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    pending_passes[:] = [now + delay for delay in PASS_DELAYS]
    log("map loaded")
    if show_fog_cleared.value:
        clear_fog()


@hook("/Script/GbxGameSystemCore.GbxAreaComponent:AreaTest", Type.POST)
def on_area_test(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    tick("AreaTest")


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    tick("ReceiveDrawHUD")


@hook(f"{ZONE_MAP}:Initialize_LevelMap_Camera_Properties", Type.POST)
def on_big_map_opening(obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    """The game has just worked out how far this map can zoom out. It zooms to this value next."""
    try:
        settings = obj.ZoneMapInputData
        if not original_zoom:
            original_zoom.append(settings.TargetSpawnScaleValue)
        nearest, furthest = original_zoom[0], obj.MaxHeight
        zoom = nearest + (furthest - nearest) * opening_zoom.value / 100
        settings.TargetSpawnScaleValue = max(zoom, nearest)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Map Reveal] couldn't set the opening zoom: {ex!r}")


def restore_zoom() -> None:
    pc = get_pc(possibly_loading=True)
    if original_zoom and pc is not None and pc.SpawnedZoneMap is not None:
        pc.SpawnedZoneMap.ZoneMapInputData.TargetSpawnScaleValue = original_zoom.pop()


@keybind("Reveal map now", "F7")
def reveal_now() -> None:
    reveal()


def on_fog_option(_option: BoolOption, value: bool) -> None:
    if value:
        clear_fog()
    else:
        restore_fog()


show_fog_cleared = BoolOption(
    "Clear map fog",
    True,
    description="Uncover the whole map as soon as you load in.",
    on_change_while_enabled=on_fog_option,
)
show_challenges = BoolOption(
    "Show crew challenges",
    True,
    description="Show crew challenges and Eridian writings without having to get close to them.",
)
unlock_stations = BoolOption(
    "Unlock fast travel",
    True,
    description="Unlock the map's fast travel stations.",
)
opening_zoom = SliderOption(
    "Big map opening zoom",
    100,
    0,
    100,
    5,
    description="How far out the big map starts when you open it. 100 is all the way, 0 is normal.",
)


def on_enable() -> None:
    now = time.monotonic()
    pending_passes[:] = [now + PASS_DELAYS[0]]


def on_disable() -> None:
    pending_passes.clear()
    restore_fog()
    restore_zoom()


build_mod()
