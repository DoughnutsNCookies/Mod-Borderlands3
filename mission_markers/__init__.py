"""Mission Markers for Borderlands 3 (runs on the bl-sdk Python SDK).

The game only shows markers for the mission you're tracking. This shows the others too, on the big
map, the minimap and in the world, with a colour for each mission.

Every objective already has a marker object in the map, switched off, with a condition for when it
applies. The game itself says whether that's true now, so any kind of mission works. Its missions are
only read, never changed: the extra markers are separate icons.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import unrealsdk
from mods_base import BoolOption, HiddenOption, ObjectFlags, SliderOption, build_mod, get_pc, hook
from unrealsdk import logging, make_struct
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from . import logic
from .logic import Mission

# The first is for the main mission. The game shows them paler than this. Icons are
# icons/<colour>_<shape>.png, and the same with _tracked: make_icons.py draws them.
COLOURS: list[tuple[str, tuple[int, int, int]]] = [
    ("orange", (255, 90, 0)),  # pure red looks like this on the map too
    ("pink", (255, 60, 220)),
    ("lime", (90, 255, 0)),
    ("purple", (110, 30, 255)),
    ("yellow", (255, 235, 0)),
]
# Side missions use every colour as a diamond, then as a circle, and so on.
SHAPES = ("diamond", "circle", "square", "triangle")
LOOKS = 1 + (len(COLOURS) - 1) * len(SHAPES)
ICONS = Path(__file__).parent / "icons"

UPDATE_SECONDS = 0.25
# The game can give an icon its own picture back, and there's no safe way to ask which one it has.
REPAINT_SECONDS = 2.0
BEING_DESTROYED = 0x8000 | 0x10000  # the game's RF_BeginDestroyed and RF_FinishDestroyed
# Looking for markers takes about 25 ms, so only do it when something has changed.
LOOK_AFTER_LOAD = (2.0, 8.0, 20.0)
LOOK_AFTER_CHANGE = (0.3, 3.0)
# A new mission's part of the map loads a few seconds after you accept it, and its characters after
# that. While a mission has no marker, keep trying.
LOOK_IF_MISSING = (6.0, 10.0, 16.0, 28.0, 45.0)
# Asking the game about the markers already found is quick, so do that often.
RECHECK_SECONDS = 1.0

GUID_TAG = 0x534D4B  # marks world icons as ours
SAME_PLACE = 600.0  # markers closer than this would cover each other
MAP_SPREAD = 2600.0  # how far apart to put them on the big map
MAP_ACROSS = 4  # how many go side by side before starting a new row
MAP_ICON_HEIGHT = 200.0
MAP_ICON_SCALE = 1.8
MINIMAP_DISTANCE = 5000.0  # how far the minimap's camera is normally
SPREAD_OUT_BEYOND = 9000.0  # further than this, markers in one direction share the minimap's edge
FAR_AWAY = 9_000_000.0
EDGE_ICON_SIZE = 65  # the space the HUD gives an icon on the minimap's edge
SHADES = {"dark": (12, 16, 22), "white": (255, 255, 255)}  # as in make_icons.py
AS_INT, AS_NUMBER = 3, 4  # the HUD's kinds of value
NORMAL, HIDDEN = -1, -2  # instead of a colour's number

MISSION_POI = "/Game/GameData/ZoneMap/POI_Types/POI_MissionObjective.POI_MissionObjective"
OFFER_POI, DLC_OFFER_POI = "POI_MissionGiver", "POI_MissionGiver_DLC"
DLC_OFFER_ICON = "UIData_MissionIcon_Available_DLC"
POINT_ICON = "/Game/UI/InWorldContainer/UIData_WaypointIcon_Mission.UIData_WaypointIcon_Mission"

MAP_LOOK = (
    "/Game/InteractiveObjects/GameSystemMachines/ZoneMap/Materials/"
    "ParamCollection_ZoneMap.ParamCollection_ZoneMap"
)
# How big the game draws your arrow. The big map goes from one to the other as you zoom out.
ARROW_MINIMAP = ("Player Icon Minimap Size", 12.0)
ARROW_BIG_MAP = (("Player Icon Scale Min", 7.0), ("Player Icon Scale Max", 20.0))


@dataclass
class Source:
    """A marker the game has in this map, and when it applies."""

    component: WeakPointer
    path: str
    missions: frozenset[str]  # every mission its condition mentions
    radius: float


@dataclass
class Marker:
    """An extra marker being shown."""

    mission: str
    component: WeakPointer
    radius: float
    slot: int = 0  # position in a block of markers for the same place
    in_world: bool = True
    number: int = 0
    map_icon: WeakPointer = field(default_factory=WeakPointer)
    on_big_map: bool | None = None  # which map is drawing it
    target: WrappedStruct | None = None
    missing_since: float | None = None


class State:
    world: str = ""
    next_update: float = 0.0
    next_check: float = 0.0
    difference: tuple[Any, ...] = ()
    same_for: int = 0
    look_at: list[float] = []
    look_if_missing_at: list[float] = []
    parts_loaded: int = 0
    find_exits: bool = True
    signature: Any = None
    sources: list[Source] = []
    links: list[tuple[str, str, str]] = []
    exits: dict[str, WeakPointer] = {}
    missions: dict[str, Mission] = {}  # active ones
    looks: dict[str, int] = {}
    tracked: str | None = None
    markers: dict[str, Marker] = {}
    textures: dict[str, WeakPointer] = {}
    container: WeakPointer = WeakPointer()
    minimap: WeakPointer = WeakPointer()
    tinted: dict[str, tuple[WeakPointer, int]] = {}
    sized: dict[str, tuple[WeakPointer, int]] = {}
    drawn: dict[str, tuple[WeakPointer, Any]] = {}
    painted: dict[str, WeakPointer] = {}  # the game's map icons that have our picture
    painted_as: Any = None
    hidden_offers: dict[str, WeakPointer] = {}  # the game's map icons that we hid
    repeat_ids: set[tuple[int, int]] = set()  # offers of missions you've done before
    repaint_at: float = 0.0
    keeper: WeakPointer = WeakPointer()
    menu_open: bool = False
    add_icons_at: float = 0.0
    next_number: int = 1
    failed: set[str] = set()


def log(message: str) -> None:
    logging.info(f"[Mission Markers] {message}")


def deref(value: Any) -> UObject | None:
    return value() if isinstance(value, WeakPointer) or callable(value) else value


def exists(obj: UObject | None) -> bool:
    """The game can destroy an object and leave its address behind. Using that crashes the game, and
    Python can't catch it. A weak pointer looks it up in the game's list of objects instead. That list
    still has the ones it's in the middle of destroying, which are just as dangerous to use."""
    return obj is not None and WeakPointer(obj)() == obj and not obj.ObjectFlags & BEING_DESTROYED


def material_of(icon: UObject | None) -> UObject | None:
    """What a map icon is drawn with, or None if it can't be changed safely."""
    material = icon.SpriteMaterial if exists(icon) else None
    return material if exists(material) else None


def live(cls: str, exact: bool = False) -> list[UObject]:
    return [o for o in unrealsdk.find_all(cls, exact) if "Default__" not in o._path_name()]


def distance(a: Any, b: Any) -> float:
    return ((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2 + (a.Z - b.Z) ** 2) ** 0.5


# ---------------------------------------------------------------- reading the game's missions


def applies(condition: UObject, context: UObject) -> bool:
    """Whether a condition is true now, according to the game."""
    game = unrealsdk.find_class("GbxCondition").ClassDefaultObject
    return bool(game.K2_EvaluateCondition(condition, context))


def parts_of(condition: UObject | None) -> list[UObject]:
    """The tests in a condition, which can be a list of lists."""
    if condition is None:
        return []
    if hasattr(condition, "Conditions"):
        return [part for inner in condition.Conditions for part in parts_of(inner)]
    return [condition]


def mission_in(part: UObject) -> str | None:
    """The mission a test is about. Kinds of test we don't know don't matter: the game does."""
    for name in ("ObjectiveRef", "ObjectiveSetRef"):
        reference = getattr(part, name, None)
        if reference is not None and reference.Mission is not None:
            return reference.Mission.Name
    mission = getattr(part, "MissionClass", None)
    return mission.Name if mission is not None else None


def missions_in(condition: UObject | None) -> frozenset[str]:
    return frozenset(name for name in map(mission_in, parts_of(condition)) if name)


def whose(condition: UObject, context: UObject, missions: dict[str, Mission]) -> str | None:
    """Which of these missions a marker is for, if it should show now. A character can matter to many
    missions, so find the one whose own part is true."""
    if not applies(condition, context):
        return None
    found = None
    for part in parts_of(condition):
        mission = mission_in(part)
        if mission not in missions or part.bInvertCondition or not applies(part, context):
            continue
        if hasattr(part, "ObjectiveRef"):
            return mission
        found = found or mission  # less exact, such as "this mission has started"
    return found


def playthrough(pc: UObject) -> WrappedStruct | None:
    component = pc.PlayerMissionComponent
    if component is None or not len(component.MissionPlaythroughs):
        return None
    index = max(component.CachedPlaythroughIndex, 0)
    return component.MissionPlaythroughs[min(index, len(component.MissionPlaythroughs) - 1)]


def station_map(station: UObject | None, context: UObject) -> str | None:
    """The map a mission points to. That can be a place, or a character who moves around."""
    if station is None:
        return None
    if station.Class.Name != "MissionLocationData":
        return str(getattr(station, "StationMapName", "")) or None
    current = station.DefaultStation
    for place in station.MissionLocations:
        # They move during the story: the last place that applies is now.
        if place.TravelStation is not None and (
            place.StationCondition is None or applies(place.StationCondition, context)
        ):
            current = place.TravelStation
    return str(current.StationMapName) if current is not None else None


def signature(pc: UObject) -> Any:
    """Changes whenever a mission does. Quick enough to check often."""
    data = playthrough(pc)
    if data is None:
        return None
    return (
        data.TrackedMission.Name if data.TrackedMission else None,
        tuple(
            (m.MissionClass.Name, m.ActiveObjectiveSet and m.ActiveObjectiveSet.Name)
            + tuple(m.ObjectivesProgress)
            for m in data.MissionList
            if m.MissionClass is not None and int(m.Status) == logic.MISSION_ACTIVE
        ),
    )


def read_missions(pc: UObject) -> None:
    data = playthrough(pc)
    State.missions, State.tracked = {}, None
    if data is None:
        return
    State.tracked = data.TrackedMission.Name if data.TrackedMission else None
    for entry in data.MissionList:
        if entry.MissionClass is None or int(entry.Status) != logic.MISSION_ACTIVE:
            continue
        details = entry.MissionClass.ClassDefaultObject
        mission = Mission(entry.MissionClass.Name, main=bool(details.bPlotCritical))
        State.missions[mission.name] = mission
        active_set = entry.ActiveObjectiveSet
        if active_set is not None and active_set.bOutOfMapWaypoints:
            station = active_set.StationOverride or details.TravelStation
            mission.target_map = station_map(station, pc)

    active = [(m.name, m.main) for m in State.missions.values()]
    looks = logic.pick_looks(active, saved_looks.value, LOOKS)
    if looks != State.looks:
        State.looks = looks
        saved_looks.value = dict(looks)
        saved_looks.save()
        log("looks: " + ", ".join(f"{name} {' '.join(appearance(name))}" for name in looks))


def find_markers() -> None:
    """Finds every mission marker loaded in this map."""
    State.sources = []
    for component in unrealsdk.find_all("MissionIconComponent", False):
        condition = component.IconEnabledCondition
        if condition is None or getattr(component, "IconData", None) is None:
            continue
        path = component._path_name()
        if "PersistentLevel" not in path:
            continue
        missions = missions_in(condition)
        if missions:
            radius = float(component.WaypointRadius)
            State.sources.append(Source(WeakPointer(component), path, missions, radius))


def find_exits() -> None:
    """Finds the exits from this map, and which maps lead where."""
    State.exits = {}
    for station in unrealsdk.find_all("LevelTravelStationComponent", False):
        data = station.LevelTravelData
        if data is None or "PersistentLevel" not in station._path_name():
            continue
        marker = getattr(station.GetOwner(), "OutOfMapWaypoint1", None)
        State.exits[data.Name] = WeakPointer(marker or station)
    State.links = []
    for data in unrealsdk.find_all("LevelTravelStationData", False):
        if data.bNoOutOfMapWaypoints or data.Name.startswith("Default__"):
            continue
        goal = data.DestinationStation
        goal_map = str(goal.StationMapName) if goal is not None else str(data.TravelToMapName)
        State.links.append((data.Name, str(data.StationMapName), goal_map))


# ---------------------------------------------------------------- choosing the markers


def wanted_markers() -> dict[str, Marker]:
    """The markers the game isn't showing itself."""
    others = {name: m for name, m in State.missions.items() if name != State.tracked}
    wanted: dict[str, Marker] = {}
    places: list[tuple[str, Any]] = []
    # Characters come before their spawners, which share the same marker.
    for source in sorted(State.sources, key=lambda s: "Spawner" in s.path):
        component = source.component() if source.missions & others.keys() else None
        if component is None or component.IconEnabledCondition is None:
            continue
        mission = whose(component.IconEnabledCondition, component, others)
        if mission is None:
            continue
        if "Spawner" in source.path and any(m == mission for m, _ in places):
            continue  # where enemies come from, when there's already a marker for the fight
        location = component.K2_GetComponentLocation()
        if any(m == mission and distance(p, location) < SAME_PLACE for m, p in places):
            continue
        places.append((mission, location))
        wanted[source.path] = Marker(mission, source.component, source.radius)

    here = {mission for mission, _ in places}
    for name, mission in others.items():
        if name in here or not mission.target_map or mission.target_map.lower() == State.world:
            continue
        way = logic.first_exit(State.links, State.world, mission.target_map)
        component = State.exits[way]() if way in State.exits else None
        if component is not None:
            wanted[f"{name} at {way}"] = Marker(name, State.exits[way], 0.0)

    taken = [i.IconLocation for i in tracked_icons()]
    for marker in wanted.values():
        location = marker.component().K2_GetComponentLocation()
        marker.slot = sum(distance(p, location) < SAME_PLACE for p in taken)
        # In the world, only one marker fits in a place.
        marker.in_world = marker.slot == 0
        taken.append(location)
    return wanted


def compare_with_game() -> None:
    """The game shows the tracked mission's markers itself, so they should be the ones this mod would
    pick. Notes any difference in the log, once, if it lasts."""
    tracked = {name: m for name, m in State.missions.items() if name == State.tracked}
    game = set()
    for icon in tracked_icons():
        component = deref(icon.IconLocationComponent)
        if component is not None and icon.MissionClass.Name in tracked:
            game.add(component._path_name())
    found = {source.path for source in State.sources}
    ours = set()
    for source in State.sources:
        component = source.component() if source.missions & tracked.keys() else None
        if component is not None and component.IconEnabledCondition is not None:
            if whose(component.IconEnabledCondition, component, tracked):
                ours.add(source.path)
    # Markers for other maps are at exits, which have no condition to compare.
    different = (State.tracked, frozenset(ours - game), frozenset((game & found) - ours))
    State.same_for = State.same_for + 1 if different == State.difference else 0
    State.difference = different
    if State.same_for == 5 and (different[1] or different[2]):
        names = [sorted(path.split("PersistentLevel.")[-1] for path in part) for part in different[1:]]
        log(f"differs from the game for {State.tracked}: only here {names[0]}, only there {names[1]}")


def tracked_icons() -> list[WrappedStruct]:
    pc = get_pc(possibly_loading=True)
    tracker = pc and pc.PlayerMissionComponent and pc.PlayerMissionComponent.CachedMissionTracker
    # It also has the missions you could accept, which don't name a mission.
    return [i for i in tracker.ActiveIcons if i.MissionClass is not None] if tracker else []


def tracked_ids() -> set[tuple[int, int]]:
    return {(i.IconGuid.A, i.IconGuid.B) for i in tracked_icons()}


def hidden_offer_ids() -> set[tuple[int, int]]:
    pc = get_pc(possibly_loading=True)
    tracker = pc and pc.PlayerMissionComponent and pc.PlayerMissionComponent.CachedMissionTracker
    if not tracker or not hide_dlc.value:
        return State.repeat_ids
    return State.repeat_ids | {
        (i.IconGuid.A, i.IconGuid.B)
        for i in tracker.ActiveIcons
        if i.IconData is not None and i.IconData.Name == DLC_OFFER_ICON
    }


# ---------------------------------------------------------------- drawing: shared


def appearance(mission: str) -> tuple[str, str]:
    colour_number, shape = logic.look(State.looks.get(mission, 0), len(COLOURS), len(SHAPES))
    return COLOURS[colour_number][0], SHAPES[shape]


def keep_loaded(obj: UObject) -> None:
    """The game unloads what nothing is using. An icon could be given a picture that's just being
    unloaded, and drawing it would crash the game later on."""
    keeper = State.keeper()
    if keeper is None:
        keeper = unrealsdk.construct_object("ObjectReferencer", None, "None", ObjectFlags.KEEP_ALIVE)
        State.keeper = WeakPointer(keeper)
    keeper.ReferencedObjects.append(obj)


def texture(mission: str, tracked: bool = False) -> UObject | None:
    name = "_".join(appearance(mission)) + ("_tracked" if tracked else "")
    found = State.textures.get(name, WeakPointer())()
    if not exists(found):
        library = unrealsdk.find_class("KismetRenderingLibrary").ClassDefaultObject
        path = (ICONS / f"{name}.png").as_posix()
        found = library.ImportFileAsTexture2D(get_pc(possibly_loading=True), path)
        if found is None:
            raise RuntimeError(f"couldn't load {path}")
        attempt("keeping the pictures loaded", keep_loaded, found)
        State.textures[name] = WeakPointer(found)
    return found


def colour(red: float, green: float, blue: float, alpha: float) -> WrappedStruct:
    return make_struct("LinearColor", R=red, G=green, B=blue, A=alpha)


def tint(obj: UObject | None, mission: str | None) -> None:
    """Colours part of the HUD or a menu, or puts it back to normal if the mission is None."""
    number = NORMAL
    if mission is not None:
        number = logic.look(State.looks.get(mission, 0), len(COLOURS), len(SHAPES))[0]
    set_colour(obj, number)


def set_colour(obj: UObject | None, number: int) -> None:
    if obj is None:
        return
    # Remember this by object, because the game reuses the same one for different missions.
    path = obj._path_name()
    known, last = State.tinted.get(path, (WeakPointer(), NORMAL))
    if known() != obj:
        last = NORMAL
    if number == last:
        return
    if number == NORMAL:
        multiply, add = colour(1, 1, 1, 1), colour(0, 0, 0, 0)
        State.tinted.pop(path, None)
    else:
        # The game's icons are pale blue, so replace that colour. Tinting it would spoil ours.
        red, green, blue = (0, 0, 0) if number == HIDDEN else (c / 255 for c in COLOURS[number][1])
        multiply, add = colour(0, 0, 0, number != HIDDEN), colour(red, green, blue, 0)
        State.tinted[path] = (WeakPointer(obj), number)
    obj.SetColorTransform(make_struct("ASColorTransform", Multiply=multiply, Add=add))
    if len(State.tinted) > 300:
        State.tinted = {k: v for k, v in State.tinted.items() if v[0]() is not None}


def set_size(obj: UObject | None, percent: int) -> None:
    if obj is None:
        return
    path = obj._path_name()
    known, last = State.sized.get(path, (WeakPointer(), 100))
    if known() != obj:
        last = 100
    if percent == last:
        return
    State.sized[path] = (WeakPointer(obj), percent)
    if percent == 100:
        del State.sized[path]
    obj.SetScale(percent, percent)
    if len(State.sized) > 300:
        State.sized = {k: v for k, v in State.sized.items() if v[0]() is not None}


# ---------------------------------------------------------------- drawing: the minimap's edge


def invoke(obj: UObject, name: str, *values: float) -> WrappedStruct:
    """Calls one of the HUD's own functions."""
    arguments = [
        make_struct("ASValue", ASType=AS_INT, ASInt=v)
        if isinstance(v, int)
        else make_struct("ASValue", ASType=AS_NUMBER, AsNumber=v)
        for v in values
    ]
    result = obj.Invoke(name, arguments)
    return result[0] if isinstance(result, tuple) else result


def draw_edge_icon(instance: UObject | None, mission: str | None, tracked: bool = False) -> None:
    """The HUD's own icon is one flat colour. This draws ours over it, the same as on the map. If the
    mission is None, it puts the HUD's back."""
    if instance is None:
        return
    path = instance._path_name()
    look = (*appearance(mission), tracked) if mission is not None else None
    known, last = State.drawn.get(path, (WeakPointer(), None))
    if known() != instance:
        last = None
    if look == last:
        return
    for number in range(instance.GetMemberValue("numChildren").ASInt):
        child = invoke(instance, "getChildAt", number).AsObject
        if child is not None and child.GetMemberValue("name").AsString != "iconBounds":
            child.SetVisible(look is None)
    # Get this last: it stops working once you ask the HUD for another object.
    surface = instance.GetMemberValue("graphics").AsObject
    invoke(surface, "clear")
    if look is None:
        State.drawn.pop(path, None)
        return
    name, shape, _ = look
    for radius, part in logic.TRACKED_RINGS if tracked else logic.RINGS:
        red, green, blue = SHADES.get(part) or dict(COLOURS)[name]
        corners = logic.outline(shape, radius * EDGE_ICON_SIZE, curve=24)
        invoke(surface, "beginFill", red << 16 | green << 8 | blue)
        invoke(surface, "moveTo", *corners[-1])
        for corner in corners:
            invoke(surface, "lineTo", *corner)
        invoke(surface, "endFill")
    State.drawn[path] = (WeakPointer(instance), look)
    if len(State.drawn) > 300:
        State.drawn = {k: v for k, v in State.drawn.items() if v[0]() is not None}


# ---------------------------------------------------------------- drawing: big map and minimap


def map_position(marker: Marker) -> WrappedStruct | None:
    component = marker.component()
    if component is None:
        return None
    location = component.K2_GetComponentLocation()
    column, row = logic.place_in_block(marker.slot, MAP_ACROSS)
    return make_struct(
        "Vector",
        X=location.X + column * MAP_SPREAD,
        Y=location.Y + row * MAP_SPREAD,
        Z=location.Z + MAP_ICON_HEIGHT,
    )


def create_map_icon(marker: Marker, viewer: UObject) -> None:
    icon_class = viewer.MissionPOIActorClass
    position = map_position(marker)
    if icon_class is None or position is None:
        return
    statics = unrealsdk.find_class("GameplayStatics").ClassDefaultObject
    transform = make_struct(
        "Transform",
        Rotation=make_struct("Quat", X=0, Y=0, Z=0, W=1),
        Translation=position,
        Scale3D=make_struct("Vector", X=1, Y=1, Z=1),
    )
    spawned = statics.BeginDeferredActorSpawnFromClass(viewer, icon_class, transform, 1, viewer)
    icon = spawned[0] if isinstance(spawned, tuple) else spawned
    if icon is None:
        return
    marker.map_icon, marker.on_big_map = WeakPointer(icon), None
    icon.ZoneMap = viewer
    statics.FinishSpawningActor(icon, transform)
    icon.K2_AttachToComponent(viewer.ZoneMapRoot, "None", 1, 1, 1, False)
    mesh = icon.StaticMesh
    icon.POIMeshComponent = mesh
    picture = texture(marker.mission)
    if (material := material_of(icon)) is not None:
        material.SetTextureParameterValue("Texture", picture)
        material.SetScalarParameterValue("Icon Size Scale", MAP_ICON_SCALE)
    mesh.SceneCaptureFlags = 1
    mesh.SetVisibility(True, False)
    viewer.AddActorToZoneMapView(icon)


def remove_map_icon(marker: Marker) -> None:
    icon = marker.map_icon()
    marker.map_icon = WeakPointer()
    if icon is not None:
        icon.GbxDestroyActor(True)


def show_on_current_map(viewer: UObject, markers: list[Marker]) -> None:
    """The minimap and the big map have a camera each, and an icon is only drawn by one of them. The
    game makes its own icons again when you switch; these stay, so move them. The minimap draws a
    marker on its edge itself, but one inside its area comes from its camera."""
    big = bool(viewer.bShowingZoneMap)
    camera = viewer.SceneCapture_MainView if big else viewer.SceneCapture_MiniMap
    if camera is None or not (big or viewer.bShowingMiniMap):
        return
    for marker in markers:
        icon = marker.map_icon()
        material = material_of(icon)
        if material is None or marker.on_big_map == big:
            continue
        viewer.AddActorToZoneMapView(icon)
        if icon.StaticMesh.OwningSceneCapture != camera:
            icon.StaticMesh.SetOwningSceneCapture(camera)
        material.SetScalarParameterValue("Minimap Active", 0 if big else 1)
        marker.on_big_map = big


def zoomed_out(viewer: UObject | None) -> float:
    """How many times more than normal the minimap shows."""
    arm = viewer.MinimapSpringArm if viewer else None
    return max(arm.TargetArmLength / MINIMAP_DISTANCE, 1.0) if arm else 1.0


def keep_size(viewer: UObject, icons: list[UObject]) -> None:
    """Icons inside the minimap shrink when it zooms out, which Driving Zoom does. Mission markers
    would soon be too small to see, so they shrink much less."""
    zoomed = zoomed_out(viewer) if viewer.bShowingMiniMap else 1.0
    for icon in icons:
        material, scale = material_of(icon), MAP_ICON_SCALE * zoomed * logic.shrink(zoomed)
        if material and abs(material.K2_GetScalarParameterValue("Icon Size Scale") - scale) > 0.01:
            material.SetScalarParameterValue("Icon Size Scale", scale)


def tracked_map_icons(viewer: UObject) -> list[UObject]:
    """The game's own icons for the tracked mission. The others are missions you could accept."""
    ids = tracked_ids()
    found = [
        deref(info.IconActor)
        for icons in (viewer.MapStaticMissionIcons, viewer.MapDynamicMissionIcons)
        for info in icons
        if (info.IconGuid.A, info.IconGuid.B) in ids
    ]
    return [icon for icon in found if material_of(icon) is not None]


def update_map(viewer: UObject) -> None:
    show = bool(not viewer.bShowingZoneMap or viewer.IsViewingCurrentLevel())
    markers = []
    for marker in State.markers.values():
        icon = marker.map_icon()
        if icon is None:
            create_map_icon(marker, viewer)
            continue
        material = material_of(icon)
        if material is None:
            continue  # it's being destroyed, so the next update makes a new one
        markers.append(marker)
        if bool(icon.StaticMesh.bVisible) != show:
            icon.StaticMesh.SetVisibility(show, False)
        position = map_position(marker)
        if position is not None and distance(position, icon.K2_GetActorLocation()) > 50:
            icon.K2_SetActorLocation(position, False, make_struct("HitResult"), True)
            material.SetVectorParameterValue(
                "POI_WPO_Offset", colour(position.X, position.Y, position.Z, 1)
            )
    show_on_current_map(viewer, markers)
    icons = [icon for icon in (marker.map_icon() for marker in markers) if icon is not None]
    keep_size(viewer, icons + tracked_map_icons(viewer))
    colour_tracked_map_icons(viewer, State.tracked)


def colour_tracked_map_icons(viewer: UObject, mission: str | None) -> None:
    """Never ask a material for its texture: if the game has unloaded that, it crashes."""
    tracked = tracked_map_icons(viewer) if mission else []
    painted = {icon._path_name(): WeakPointer(icon) for icon in tracked}
    for path, pointer in State.painted.items():
        icon = pointer()
        # The game uses this one for something else now.
        if path not in painted and (material := material_of(icon)) is not None:
            material.SetTextureParameterValue("Texture", icon.SpriteTexture)
    now = time.monotonic()
    paint_as = mission and (appearance(mission), bool(viewer.bShowingZoneMap), bool(viewer.bShowingMiniMap))
    everything = paint_as != State.painted_as or now >= State.repaint_at
    if everything:
        State.painted_as, State.repaint_at = paint_as, now + REPAINT_SECONDS
    for icon in tracked:
        before = State.painted.get(icon._path_name(), WeakPointer())()
        if everything or before != icon:
            material_of(icon).SetTextureParameterValue("Texture", texture(mission, tracked=True))
    State.painted = painted


def is_repeat_offer(entry: WrappedStruct, finished: set[str]) -> bool:
    # One that isn't loaded can't be checked, so it counts as new.
    missions = list(entry.DirectorMissions)
    offered = [(m.Name, bool(m.ClassDefaultObject.bRepeatable)) if m else ("", False) for m in missions]
    return logic.only_a_repeat(offered, finished)


def finished_missions() -> set[str]:
    pc = get_pc(possibly_loading=True)
    data = playthrough(pc) if pc else None
    return {
        entry.MissionClass.Name
        for entry in (data.MissionList if data else ())
        if entry.MissionClass is not None and int(entry.Status) == logic.MISSION_COMPLETE
    }


def hide_offers(viewer: UObject, dlc: bool, repeats: bool) -> None:
    """The markers for starting a DLC, or for a mission you've done before. Hiding one doesn't stop you
    from accepting its mission."""
    finished = finished_missions() if repeats else set()
    hidden: dict[str, WeakPointer] = {}
    State.repeat_ids = set()
    for icons in (viewer.MapStaticMissionIcons, viewer.MapDynamicMissionIcons):
        for info in icons:
            entry = info.MissionWaypointEntry
            kind = entry.PointOfInterestType.Name if entry.PointOfInterestType is not None else ""
            hide = dlc and kind == DLC_OFFER_POI
            if repeats and kind in (OFFER_POI, DLC_OFFER_POI) and is_repeat_offer(entry, finished):
                hide = True
                State.repeat_ids.add((info.IconGuid.A, info.IconGuid.B))
            icon = deref(info.IconActor)
            if not exists(icon):
                continue
            path = icon._path_name()
            if hide:
                hidden[path] = WeakPointer(icon)
            elif path not in State.hidden_offers or State.hidden_offers[path]() != icon:
                continue  # never hidden, so leave it to the game
            here = info.IconLocation
            # Moved as well, or its name would still pop up when you point at the empty spot.
            place = make_struct("Vector", X=FAR_AWAY if hide else here.X, Y=here.Y, Z=here.Z)
            if distance(icon.K2_GetActorLocation(), place) > 1000:
                icon.K2_SetActorLocation(place, False, make_struct("HitResult"), True)
            if bool(icon.StaticMesh.bVisible) == hide:
                icon.StaticMesh.SetVisibility(not hide, False)
    State.hidden_offers = hidden


def size_arrow(pc: UObject, size: float) -> None:
    """Your own arrow. These are the game's settings for this map, so a new map starts with its own."""
    settings = unrealsdk.find_object("MaterialParameterCollection", MAP_LOOK)
    library = unrealsdk.find_class("KismetMaterialLibrary").ClassDefaultObject
    name, normal = ARROW_MINIMAP
    wanted = {name: normal * logic.arrow_on_minimap(size, zoomed_out(pc.SpawnedZoneMap))}
    wanted |= {name: normal * size for name, normal in ARROW_BIG_MAP}
    for name, value in wanted.items():
        if abs(library.GetScalarParameterValue(pc, settings, name) - value) > 0.01:
            library.SetScalarParameterValue(pc, settings, name, value)


# ---------------------------------------------------------------- drawing: in the world


def current(pointer_name: str, cls: str) -> UObject | None:
    found = getattr(State, pointer_name)()
    if found is None:
        found = next(iter(live(cls)), None)
        setattr(State, pointer_name, WeakPointer(found) if found else WeakPointer())
    return found


def add_to_world(marker: Marker, container: UObject) -> None:
    component = marker.component()
    if component is None:
        return
    marker.number = State.next_number
    State.next_number += 1
    marker.target = make_struct(
        "HUDInWorldIconTargetInfo",
        IconData=unrealsdk.find_object("InWorldIconData", POINT_ICON),
        Actor=component.GetOwner(),
        LocationComponent=component,
        Radius=marker.radius,
        Guid=make_struct("Guid", A=GUID_TAG, B=marker.number, C=0, D=1),
    )
    container.RegisterTarget(marker.target)


def remove_from_world(marker: Marker, container: UObject | None) -> None:
    if marker.target is not None and container is not None:
        container.UnregisterTarget(marker.target)
    marker.target = None


def update_world(now: float) -> None:
    container = current("container", "GFxInWorldIconContainer")
    if container is None:
        return
    show = show_in_world.value
    ours = {}
    game_ids, hidden_offers = tracked_ids(), hidden_offer_ids()
    for icon in container.ActiveIcons:
        guid = icon.TargetGuid
        if guid.A == GUID_TAG:
            ours[guid.B] = icon
        elif (guid.A, guid.B) in hidden_offers:
            set_colour(icon, HIDDEN)
        else:
            tint(icon, State.tracked if (guid.A, guid.B) in game_ids else None)
    for marker in State.markers.values():
        if not (show and marker.in_world):
            remove_from_world(marker, container)
        elif marker.target is None:
            add_to_world(marker, container)
            marker.missing_since = None
        elif marker.number in ours:
            marker.missing_since = None
            tint(ours[marker.number], marker.mission)
        elif marker.missing_since is None:
            marker.missing_since = now
        elif now - marker.missing_since > 3:
            # The HUD was rebuilt without it.
            remove_from_world(marker, container)


def our_minimap_icons(widget: UObject) -> list[WrappedStruct]:
    """The ones added here. The game's own mission markers have another type."""
    return [
        icon
        for icon in widget.TrackedIcons
        if int(icon.TrackedType) == 0 and icon.bStaticIconLocation and icon.IconFrameName == "Waypoint"
    ]


def add_minimap_icon(widget: UObject, owner: UObject) -> None:
    component = unrealsdk.construct_object("OakMinimapIconComponent", owner)
    icon = component.MinimapIconProperties
    icon.ZoneMapPOIData.PointOfInterestType = unrealsdk.find_object("ZoneMapPOITypeData", MISSION_POI)
    icon.TargetActor = owner
    icon.IconFrameName = "Waypoint"
    icon.bStaticIconLocation = True
    icon.bClampRadarEdge = True  # without this, the game ignores the icon
    icon.bShouldBeVisibleIfInRange = True
    widget.OnMinimapIconComponentBeginTracking(component)


def park_minimap_icon(icon: WrappedStruct) -> None:
    """The game has no working way to remove one, so hide it until it's needed again."""
    icon.bClampRadarEdge = False
    icon.IconLocation.X = icon.IconLocation.Y = FAR_AWAY
    set_colour(icon.IconInstance, HIDDEN)


def update_minimap(now: float) -> None:
    widget = current("minimap", "GFxMinimapWidget")
    pc = get_pc(possibly_loading=True)
    if widget is None or pc is None or pc.Pawn is None:
        return
    player = pc.Pawn.K2_GetActorLocation()
    reach = viewer_reach(pc)
    sizes: list[tuple[UObject | None, float]] = []  # each mission marker, and how far away it is
    game_ids, hidden_offers = tracked_ids(), hidden_offer_ids()
    for icon in widget.TrackedIcons:
        if int(icon.TrackedType) == 0:
            continue
        guid = (icon.TargetGuid.A, icon.TargetGuid.B)
        if guid in hidden_offers:
            set_colour(icon.IconInstance, HIDDEN)
            continue
        theirs = guid in game_ids
        actor = deref(icon.TargetActor)
        moving = actor is not None and not icon.bStaticIconLocation
        away = distance(actor.K2_GetActorLocation() if moving else icon.IconLocation, player)
        area = theirs and icon.bIsAreaWaypoint and away - icon.WaypointRadius < reach
        tint(icon.IconInstance, State.tracked if area else None)
        attempt(
            "drawing the tracked mission on the minimap",
            draw_edge_icon, icon.IconInstance, State.tracked if theirs and not area else None, True,
        )
        if not theirs:
            set_size(icon.IconInstance, 100)
        elif area:
            # It's drawn as a circle now, showing the real size of the area.
            set_size(icon.IconInstance, 100)
            sizes.append((None, away))
        else:
            sizes.append((icon.IconInstance, away))

    markers = [m for m in State.markers.values() if m.map_icon() and m.component()]
    icons = our_minimap_icons(widget)
    if len(icons) < len(markers) and now >= State.add_icons_at:
        # They turn up a moment after being added.
        State.add_icons_at = now + 1
        for marker in markers[len(icons) :]:
            add_minimap_icon(widget, marker.map_icon())
        # Adding one can move the game's whole list. Writing to where it was would damage whatever is
        # there now, and crash the game some time later, so look them up again.
        icons = our_minimap_icons(widget)

    for icon, marker in zip(icons, markers, strict=False):
        place = map_position(marker)
        away = distance(marker.component().K2_GetComponentLocation(), player)
        sizes.append((icon.IconInstance, away))
        if distance(place, player) > SPREAD_OUT_BEYOND:
            real = marker.component().K2_GetComponentLocation()
            place.X, place.Y = logic.fan_out((player.X, player.Y), (real.X, real.Y), marker.slot)
        icon.IconLocation.X, icon.IconLocation.Y, icon.IconLocation.Z = place.X, place.Y, place.Z
        icon.bClampRadarEdge = True
        if deref(icon.TargetActor) is not None:
            # An icon needs a target to be created, but then follows it instead of IconLocation.
            icon.TargetActor = None
        set_colour(icon.IconInstance, NORMAL)
        draw_edge_icon(icon.IconInstance, marker.mission)
    for icon in icons[len(markers) :]:
        park_minimap_icon(icon)

    closest = min((away for _, away in sizes), default=0.0)
    zoomed = zoomed_out(pc.SpawnedZoneMap)
    for instance, away in sizes:
        percent = logic.marker_size(away, closest) if size_by_distance.value else 100
        set_size(instance, logic.edge_size(percent, zoomed))


def viewer_reach(pc: UObject) -> float:
    """Roughly how far the minimap shows, which Driving Zoom changes."""
    arm = pc.SpawnedZoneMap and pc.SpawnedZoneMap.MinimapSpringArm
    return arm.TargetArmLength * 1.2 if arm else 6000.0


# ---------------------------------------------------------------- drawing: the mission list


def update_mission_list() -> None:
    """Colours the names in the mission log to match, so you can tell which is which."""
    for menu in live("GFxMissionLogMenu"):
        items = menu.MissionBoxItems
        for cell in live("GFxMissionLogMenuItemCell"):
            index = cell.ListIndex
            mission = None
            if 0 <= index < len(items) and items[index].MissionClass is not None:
                name = items[index].MissionClass.Name
                mission = name if name in State.missions else None
            tint(cell.MissionName, mission)
            if mission is not None:
                attempt("naming shapes in the mission list", name_shape, cell.MissionName, mission)


def name_shape(field_: UObject, mission: str) -> None:
    """Colours repeat for shapes other than the diamond, so say which shape it is."""
    shape = appearance(mission)[1]
    if shape == SHAPES[0]:
        return
    text = field_.GetMemberValue("text")
    if text.AsString and not text.AsString.endswith(f"({shape})"):
        text.AsString = f"{text.AsString} ({shape})"
        field_.SetMemberValue("text", text)


# ---------------------------------------------------------------- keeping it up to date


def clear() -> None:
    container = State.container()
    for marker in State.markers.values():
        remove_map_icon(marker)
        remove_from_world(marker, container)
    State.markers = {}


def show(wanted: dict[str, Marker]) -> None:
    container = State.container()
    for key, marker in list(State.markers.items()):
        new = wanted.get(key)
        if new is not None and (new.mission, new.slot) == (marker.mission, marker.slot):
            continue
        remove_map_icon(marker)
        remove_from_world(marker, container)
        del State.markers[key]
    added = [key for key in wanted if key not in State.markers]
    for key in added:
        State.markers[key] = wanted[key]
    if added:
        names = [f"{State.markers[k].mission}: {k.split('PersistentLevel.')[-1]}" for k in added]
        log(f"showing {len(State.markers)} extra, new: " + "; ".join(names))


def attempt(name: str, function: Any, *args: Any) -> None:
    """One part failing shouldn't stop the others. Only log it the first time."""
    try:
        function(*args)
    except Exception as ex:  # noqa: BLE001
        if name not in State.failed:
            State.failed.add(name)
            logging.error(f"[Mission Markers] {name} failed: {ex!r}")


def look_soon(now: float) -> None:
    State.look_at = [now + s for s in LOOK_AFTER_CHANGE]
    State.look_if_missing_at = [now + s for s in LOOK_IF_MISSING]


def time_to_look(now: float) -> bool:
    due = bool(State.look_at) and now >= State.look_at[0]
    if State.look_if_missing_at and now >= State.look_if_missing_at[0]:
        State.look_if_missing_at.pop(0)
        have = {marker.mission for marker in State.markers.values()} | {State.tracked}
        due = due or not have.issuperset(State.missions)
    if due:
        State.look_at = [t for t in State.look_at if t > now]
    return due


def look(pc: UObject) -> None:
    State.world = pc.Outer._path_name().split(".")[0].lower()
    read_missions(pc)
    find_markers()
    if State.find_exits:
        find_exits()
        State.find_exits = False
    show(wanted_markers())


def update() -> None:
    now = time.monotonic()
    if now < State.next_update:
        return
    State.next_update = now + UPDATE_SECONDS
    pc = get_pc()
    viewer = pc and pc.SpawnedZoneMap
    if not viewer or pc.Pawn is None:
        return

    latest = signature(pc)
    parts = len(pc.Outer.Outer.Levels)
    if parts != State.parts_loaded:
        State.parts_loaded, State.find_exits = parts, True
        look_soon(now)
    elif latest != State.signature:
        look_soon(now)
    State.signature = latest
    menu_open = bool(viewer.bEchoMenuOpen)
    if menu_open and not State.menu_open:
        State.look_at.insert(0, now)
    State.menu_open = menu_open

    if not State.look_at and any(m.component() is None for m in State.markers.values()):
        look_soon(now)  # a character left, for example

    if time_to_look(now):
        look(pc)
    elif now >= State.next_check:
        State.next_check = now + RECHECK_SECONDS
        show(wanted_markers())
        attempt("comparing with the game", compare_with_game)

    attempt("the big map", update_map, viewer)
    attempt("hiding mission offers", hide_offers, viewer, hide_dlc.value, hide_repeats.value)
    attempt("your arrow", size_arrow, pc, arrow_size.value)
    attempt("markers in the world", update_world, now)
    attempt("the minimap", update_minimap, now)
    if menu_open and not viewer.bShowingZoneMap:
        attempt("the mission list", update_mission_list)


def start() -> None:
    now = time.monotonic()
    State.markers = {}
    State.sources = []
    State.sized = {}
    State.failed = set()
    State.signature = None
    State.parts_loaded = 0
    State.find_exits = True
    State.look_if_missing_at = []
    State.container = WeakPointer()
    State.minimap = WeakPointer()
    State.look_at = [now + s for s in LOOK_AFTER_LOAD]


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    try:
        update()
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Mission Markers] failed, trying again in 10 seconds: {ex!r}")
        State.next_update = time.monotonic() + 10


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    # The old map took its icons with it.
    start()


saved_looks: HiddenOption[dict[str, int]] = HiddenOption("mission_colours", {})
show_in_world = BoolOption(
    "Show in the world",
    True,
    description="Also show the other missions' markers while you're playing, not only on the maps.",
)
hide_dlc = BoolOption(
    "Hide DLC mission offers",
    True,
    description="Hide the markers for starting a DLC. You can still accept those missions.",
)
hide_repeats = BoolOption(
    "Hide repeatable missions",
    True,
    description="Hide the markers for doing a finished mission again. You can still accept those missions.",
)
size_by_distance = BoolOption(
    "Size by distance",
    True,
    description="On the minimap, make the closest mission's marker the biggest.",
)

arrow_size = SliderOption(
    "Your arrow's size",
    2.0,
    1.0,
    4.0,
    0.25,
    False,
    description="How big the arrow showing where you are and which way you face is. 1 is the game's size.",
)


def on_enable() -> None:
    start()


def on_disable() -> None:
    clear()
    pc = get_pc(possibly_loading=True)
    if pc is not None and pc.SpawnedZoneMap is not None:
        attempt("resetting the big map", colour_tracked_map_icons, pc.SpawnedZoneMap, None)
        attempt("resetting your arrow", size_arrow, pc, 1.0)
        attempt("showing mission offers", hide_offers, pc.SpawnedZoneMap, False, False)
    minimap = State.minimap()
    ours = our_minimap_icons(minimap) if minimap is not None else []
    parked = {icon.IconInstance._path_name() for icon in ours if icon.IconInstance}
    for icon in ours:
        attempt("hiding minimap icons", park_minimap_icon, icon)
    for obj, _ in list(State.drawn.values()):
        attempt("resetting icons", draw_edge_icon, obj(), None)
    for path, (obj, _) in list(State.tinted.items()):
        if path not in parked:
            attempt("resetting colours", tint, obj(), None)
    # The parked ones stay hidden, so remember that for when the mod is turned on again.
    State.tinted = {path: State.tinted[path] for path in parked if path in State.tinted}
    for obj, _ in list(State.sized.values()):
        attempt("resetting sizes", set_size, obj(), 100)
    State.sized = {}


build_mod()
