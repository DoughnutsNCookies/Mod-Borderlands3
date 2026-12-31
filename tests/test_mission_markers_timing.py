"""Checks when Mission Markers looks for markers, using a fake game clock."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))


class Weak:
    destroyed = []

    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return None if any(gone is self.obj for gone in Weak.destroyed) else self.obj


class Generic:
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, _name, value, *_a, **_kw):
        self.value = value


u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: None, error=print)
u.make_struct = None
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.BoolOption = b.HiddenOption = b.SliderOption = Generic
b.ObjectFlags = NS(KEEP_ALIVE=0x80)
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
mm = importlib.import_module("mission_markers")

clock, looks = [100.0], []
mm.time = NS(monotonic=lambda: clock[0])
parts = [0] * 20
viewer = NS(MinimapSpringArm=NS(TargetArmLength=5000.0), bEchoMenuOpen=False, bShowingZoneMap=False,
            bShowingMiniMap=True)
pc = NS(PlayerMissionComponent=None, SpawnedZoneMap=viewer, Pawn=NS(), Outer=NS(Outer=NS(Levels=parts)))
quests, loaded = {"Main"}, {"Main"}  # accepted, and the ones whose markers are in the map
mm.signature = lambda _pc: tuple(sorted(quests))
mm.attempt = lambda *_a: None


def look(_pc):
    looks.append(round(clock[0] - since[0], 1))
    mm.State.missions = dict.fromkeys(quests)
    mm.State.markers = {q: NS(mission=q, component=lambda q=q: 1 if q in loaded else None) for q in quests & loaded}


mm.look = look
checks = []
real_wanted, real_show = mm.wanted_markers, mm.show
mm.wanted_markers, mm.show = lambda: checks.append(clock[0]), lambda _wanted: None
since = [100.0]


def play(seconds):
    since[0] = clock[0]
    looks.clear()
    for _ in range(int(seconds * 20)):
        clock[0] += 0.05
        mm.update()
    return list(looks)


mm.start()
play(120)
assert play(300) == [], "never looks while nothing changes"

# Accept a mission whose part of the map loads after 11 seconds
quests.add("HeadCase")
play(11)
assert "HeadCase" not in mm.State.markers
parts.append(0)
loaded.add("HeadCase")
found = play(5)
assert "HeadCase" in mm.State.markers and found[0] < 0.8, found
assert play(100) == [], "and then it stops looking"

# A character who appears late, without any part of the map loading
quests.add("Talk")
play(20)
loaded.add("Talk")
play(10)
assert "Talk" in mm.State.markers

# A mission with no marker anywhere: it gives up
quests.add("Nowhere")
tries = play(60)
assert 5 <= len(tries) <= 7 and play(300) == [], tries

# In between, it only asks the game about the markers it has already found, about once a second
checks.clear()
assert play(60) == [] and 45 <= len(checks) <= 61, len(checks)

# A character leaves: it looks again, once, and doesn't put that off for ever
loaded.discard("Talk")
assert len(play(10)) >= 1 and "Talk" not in mm.State.markers
loaded.add("Talk")
play(60)

# Opening the menu always looks straight away
viewer.bEchoMenuOpen = True
assert play(5) == [0.1] or len(looks) == 1

# ---- Colours: the game reuses one icon for whichever mission is tracked
V = lambda x=0.0, y=0.0, z=0.0: NS(X=x, Y=y, Z=z)
mm.make_struct = lambda _name, **kw: NS(**kw)
mm.State.tinted = {}
mm.State.looks = {"Main": 0, "Gold": 1, "Head": 2}


class Clip:
    """A part of the HUD: the picture the game puts in an icon, or its surface for drawing on."""

    def __init__(self, name=""):
        self.name, self.visible, self.shapes, self.stale = name, True, [], False

    def GetMemberValue(self, _name):
        return NS(AsString=self.name)

    def SetVisible(self, shown):  # the game ignores SetMemberValue("visible")
        self.visible = shown

    def Invoke(self, name, values):
        assert not self.stale, "drawing on this does nothing now"
        values = [v.ASInt if v.ASType == 3 else v.AsNumber for v in values]
        if name == "clear":
            self.shapes = []
        elif name == "beginFill":
            self.shapes.append((values[0], []))
        elif name == "lineTo":
            self.shapes[-1][1].append(tuple(values))
        return NS(), values


class Icon:
    def __init__(self, name):
        self.name, self.flat, self.size = name, None, 100
        self.surface, self.parts = Clip(), [Clip("iconBounds"), Clip("instance147")]

    def GetMemberValue(self, name):
        self.surface.stale = name != "graphics"
        return NS(AsObject=self.surface) if name == "graphics" else NS(ASInt=len(self.parts))

    def Invoke(self, name, values):
        assert name == "getChildAt"
        self.surface.stale = True  # as in the game
        return NS(AsObject=self.parts[values[0].ASInt]), values

    @property
    def colour(self):
        """What you'd see: the drawing if there is one, otherwise the flat colour."""
        assert bool(self.surface.shapes) != self.parts[1].visible, "one or the other"
        assert self.parts[0].visible, "the game needs this one for the size"
        if self.flat == "hidden" or not self.surface.shapes:
            return self.flat
        assert self.flat is None, "a flat colour would cover the border"
        fill = next(f for f, _ in self.surface.shapes if f not in (0x0C1016, 0xFFFFFF))
        return tuple((fill >> s & 255) / 255 for s in (16, 8, 0))

    def _path_name(self):
        return self.name

    def SetScale(self, x, y):
        assert x == y
        self.size = x

    def SetColorTransform(self, t):
        self.flat = None if t.Multiply.R else (t.Add.R, t.Add.G, t.Add.B) if t.Multiply.A else "hidden"


rgb = lambda i: tuple(c / 255 for c in mm.COLOURS[i][1])
shared = Icon("pooled")
for mission, number in (("Gold", 1), ("Head", 2), ("Gold", 1), ("Main", 0)):
    mm.tint(shared, mission)
    assert shared.colour == rgb(number), (mission, shared.colour)
mm.tint(shared, None)
assert shared.colour is None

# The drawing has a dark border, or a white one for the tracked mission, and can be put back
drawing = Icon("drawn")
mm.draw_edge_icon(drawing, "Gold")
assert [f for f, _ in drawing.surface.shapes] == [0x0C1016, 0xFF3CDC, 0x0C1016] and drawing.colour == rgb(1)
widths = [max(x for x, _ in corners) for _, corners in drawing.surface.shapes]
assert widths == sorted(widths, reverse=True) and 25 < widths[0] < 32.5, "border outside, within the icon"
mm.draw_edge_icon(drawing, "Gold", True)
assert [f for f, _ in drawing.surface.shapes][:3] == [0xFFFFFF, 0x0C1016, 0xFF3CDC]
mm.draw_edge_icon(drawing, None)
assert drawing.colour is None and not drawing.surface.shapes and drawing.parts[1].visible
mm.State.looks["Round"] = len(mm.COLOURS)  # the first one after the diamonds
mm.draw_edge_icon(drawing, "Round")
assert len(drawing.surface.shapes[0][1]) == 24, "its shape shows on the edge too"

# ---- Minimap: every other quest stays on it, whichever one is tracked
entries, waiting = [], []


class Place(NS):
    """One place in the game's list. Writing to it after the list has moved corrupts the game."""

    def __setattr__(self, name, value):
        assert not self.__dict__.get("moved"), f"wrote {name} to the list's old place"
        self.__dict__[name] = value


def move_list():
    for i, old in enumerate(entries):
        if isinstance(old, Place):
            entries[i] = Place(**old.__dict__)
            old.__dict__["moved"] = True


def begin(component):
    p = component.MinimapIconProperties
    # The real game quietly ignores an icon without all of these.
    if not (getattr(p, "bClampRadarEdge", False) and p.TargetActor and p.ZoneMapPOIData.PointOfInterestType):
        return
    move_list()
    waiting.append(Place(TrackedType=0, bStaticIconLocation=True, IconFrameName="Waypoint", bClampRadarEdge=False,
                      IconLocation=V(), TargetActor=p.TargetActor, IconInstance=Icon(f"i{len(entries) + len(waiting)}")))


widget = NS(TrackedIcons=entries, OnMinimapIconComponentBeginTracking=begin)
u.construct_object = lambda *_a: NS(MinimapIconProperties=NS(ZoneMapPOIData=NS(), IconLocation=V()))
u.find_object = lambda *_a: "poi"
mm.current = lambda *_a: widget
mm.tracked_icons = lambda: []
pc.Pawn = NS(K2_GetActorLocation=lambda: V())


def marker(mission, x, y, slot):
    place = Weak(NS(K2_GetComponentLocation=lambda: V(x, y)))
    return mm.Marker(mission, place, 0.0, slot=slot, map_icon=Weak(NS()))


def minimap(*markers):
    mm.State.markers = {str(i): m for i, m in enumerate(markers)}
    for _ in range(12):
        clock[0] += 0.25
        mm.update_minimap(clock[0])
        entries.extend(waiting)
        waiting.clear()
    return [e for e in entries if e.IconInstance.colour != "hidden"]


main, gold, head = (marker(m, 90000.0, 0.0, s) for s, m in enumerate(("Main", "Gold", "Head")))
seen = minimap(main, gold)
assert [e.IconInstance.colour for e in seen] == [rgb(0), rgb(1)] and all(e.bClampRadarEdge for e in seen)
assert len({round(e.IconLocation.Y) for e in seen}) == 2, "side by side, not stacked"
assert all(e.TargetActor is None for e in seen), "or the game would ignore those places"
seen = minimap(main, head)  # switched to tracking Gold
assert [e.IconInstance.colour for e in seen] == [rgb(0), rgb(2)] and len(entries) == 2, "reuses its icons"
assert len(minimap(main)) == 1 and not entries[1].bClampRadarEdge, "spares are hidden"
assert len(minimap(main, gold, head)) == 3 and len(entries) == 3
near = minimap(marker("Gold", 3000.0, 0.0, 0))
assert (near[0].IconLocation.X, near[0].IconLocation.Y) == (3000.0, 0.0), "exact when close"
assert minimap() == []

# ---- Sizes: the closest is the biggest, including the game's own marker for the tracked quest
def theirs(x, area=False, radius=0, kind=1):
    guid = NS(A=7, B=8) if kind == 1 else NS(A=1, B=1)
    return NS(TrackedType=kind, bStaticIconLocation=True, IconFrameName="Waypoint", TargetGuid=guid, TargetActor=None,
              IconLocation=V(x), bIsAreaWaypoint=area, WaypointRadius=radius, IconInstance=Icon("theirs"))


mm.tracked_icons = lambda: [NS(IconGuid=NS(A=7, B=8), MissionClass=NS())]
tracked = theirs(10000.0)
entries.append(tracked)
far, further = marker("Gold", 40000.0, 0.0, 0), marker("Head", 90000.0, 0.0, 0)
minimap(far, further)
of = lambda m: next(e.IconInstance.size for e in entries if e.IconInstance.colour == rgb({"Gold": 1, "Head": 2}[m.mission]))
assert tracked.IconInstance.size == 115 > of(far) > of(further) >= 55
tracked.IconLocation.X = 200000.0  # drive away from it, so another is closest
minimap(far, further)
assert of(far) == 115 > of(further) > tracked.IconInstance.size
# Inside a search area the game draws a circle, which must keep its real size
tracked.bIsAreaWaypoint, tracked.WaypointRadius, tracked.IconLocation.X = True, 1500, 3000.0
minimap(far, further)
assert tracked.IconInstance.size == 100 and of(far) < 115
# An icon the game reuses for something else goes back to normal
tracked.IconLocation.X = 100000.0
minimap(far, further)
assert tracked.IconInstance.size < 115
tracked.TrackedType, tracked.TargetGuid = 2, NS(A=1, B=1)
minimap(far, further)
assert tracked.IconInstance.size == 100 and tracked.IconInstance.colour is None
mm.size_by_distance.value = False
minimap(far, further)
assert of(far) == of(further) == 100
mm.size_by_distance.value = True

# ---- Missions you could accept: they're never painted as the tracked one, and DLC ones are hidden
offer = lambda a, data: NS(IconGuid=NS(A=a, B=1), MissionClass=None, IconData=NS(Name=data))
pc.PlayerMissionComponent = NS(CachedMissionTracker=NS(ActiveIcons=[
    NS(IconGuid=NS(A=7, B=8), MissionClass=NS(), IconData=NS(Name="UIData_WaypointIcon_Mission")),
    offer(20, "UIData_MissionIcon_Available"), offer(21, "UIData_MissionIcon_Available_DLC")]))
# The real functions, not the stand-ins above
source = Path(mm.__file__).read_text(encoding="utf-8")
start = source.index("def tracked_icons()")
exec(compile(source[start : source.index("# ----", start)], "ids", "exec"), mm.__dict__)
assert mm.tracked_ids() == {(7, 8)} and mm.hidden_offer_ids() == {(21, 1)}
mm.State.tracked = "Main"


class Material:
    ObjectFlags = 0

    def __init__(self, icon):
        self.icon, self.times = icon, 0

    def SetTextureParameterValue(self, _name, picture):
        assert not getattr(self, "gone", False), "the game would crash here"
        self.icon.now, self.times = picture, self.times + 1

    def K2_GetTextureParameterValue(self, _name):
        raise AssertionError("crashes the game when that texture has been unloaded")


class MapIcon:
    ObjectFlags = 0

    def __init__(self, x):
        self.at, self.SpriteTexture = V(x), "game's own"
        self.StaticMesh = NS(bVisible=True)
        self.StaticMesh.SetVisibility = lambda on, _c, m=self.StaticMesh: setattr(m, "bVisible", on)
        self.now = "game's own"
        self.path, self.SpriteMaterial = f"icon{x}", Material(self)

    def _path_name(self):
        return self.path

    def K2_GetActorLocation(self):
        return self.at

    def K2_SetActorLocation(self, place, *_a):
        self.at = place


on_map = lambda guid, x, kind: NS(IconGuid=NS(A=guid[0], B=guid[1]), IconActor=Weak(MapIcon(x)), IconLocation=V(x),
                                  MissionWaypointEntry=NS(PointOfInterestType=NS(Name=kind), DirectorMissions=[]))
tracked_one, normal, dlc = (on_map((7, 8), 10.0, "POI_MissionObjective"), on_map((20, 1), 20.0, "POI_MissionGiver"),
                            on_map((21, 1), 30.0, "POI_MissionGiver_DLC"))
viewer.MapStaticMissionIcons, viewer.MapDynamicMissionIcons = [tracked_one, normal, dlc], []
mm.texture = lambda mission, tracked=False: f"{mission} tracked"
mm.colour_tracked_map_icons(viewer, "Main")
mm.colour_tracked_map_icons(viewer, "Main")
mm.hide_offers(viewer, True, False)
assert [i.IconActor().now for i in (tracked_one, normal, dlc)] == ["Main tracked", "game's own", "game's own"]
assert [i.IconActor().StaticMesh.bVisible for i in (tracked_one, normal, dlc)] == [True, True, False]
assert dlc.IconActor().at.X > 1_000_000
mm.hide_offers(viewer, False, False)
assert dlc.IconActor().StaticMesh.bVisible and dlc.IconActor().at.X == 30.0, "comes back when turned off"
# An offer to repeat a mission is hidden everywhere, until there's a new mission at the same place
quest = lambda name, repeatable: NS(Name=name, ClassDefaultObject=NS(bRepeatable=repeatable))
pc.PlayerMissionComponent.CachedPlaythroughIndex = 0
pc.PlayerMissionComponent.MissionPlaythroughs = [NS(MissionList=[NS(MissionClass=quest("Arena", True), Status=2),
                                                                NS(MissionClass=None, Status=0)])]
is_shown = lambda i: i.IconActor().StaticMesh.bVisible and i.IconActor().at.X == i.IconLocation.X
offers = normal.MissionWaypointEntry
for missions, shown in (([quest("Dash_Repeatable_C", True)], False), ([quest("Arena", True)], False),
                        ([quest("Arena", True), quest("New", False)], True), ([quest("Arena", True)], False),
                        ([None], True), ([quest("Raid", True)], True), ([quest("Arena", True)], False)):
    offers.DirectorMissions = missions
    mm.hide_offers(viewer, False, True)
    assert is_shown(normal) == shown and is_shown(dlc) and is_shown(tracked_one), missions
    assert mm.State.repeat_ids == (set() if shown else {(20, 1)})
assert mm.hidden_offer_ids() == {(20, 1), (21, 1)}
mm.hide_offers(viewer, False, False)
assert is_shown(normal) and mm.hidden_offer_ids() == {(21, 1)}, "comes back when turned off"
normal.IconActor().StaticMesh.bVisible, offers.DirectorMissions = False, [quest("New", False)]
mm.hide_offers(viewer, True, True)
mm.hide_offers(viewer, False, False)
assert not normal.IconActor().StaticMesh.bVisible, "one the game hid itself is left alone"
normal.IconActor().StaticMesh.bVisible, offers.DirectorMissions = True, []

# The game uses the tracked mission's icon for one you could accept: it gets its own picture back
tracked_one.IconGuid = NS(A=20, B=1)
mm.colour_tracked_map_icons(viewer, "Main")
assert tracked_one.IconActor().now == "game's own"
tracked_one.IconGuid = NS(A=7, B=8)
mm.colour_tracked_map_icons(viewer, "Main")
mm.colour_tracked_map_icons(viewer, None)
assert tracked_one.IconActor().now == "game's own", "and when the mod is turned off"

# The game destroyed an icon or its material but still lists it (this crashed the game on 28 December)
mm.colour_tracked_map_icons(viewer, "Main")
stale = tracked_one.IconActor()
stale.SpriteMaterial.gone = True
Weak.destroyed = [stale.SpriteMaterial]
mm.colour_tracked_map_icons(viewer, "Main")
mm.colour_tracked_map_icons(viewer, None)
assert mm.tracked_map_icons(viewer) == []
Weak.destroyed = [stale, dlc.IconActor()]
assert mm.tracked_map_icons(viewer) == []
mm.hide_offers(viewer, True, False)
Weak.destroyed = []
assert dlc.IconActor().StaticMesh.bVisible, "left alone"

# Still in the game's list, but it's in the middle of destroying it (this crashed the game on 30 December)
mm.State.repaint_at = 0
for flags in (0x8000, 0x18000):
    stale.SpriteMaterial.ObjectFlags = flags
    mm.colour_tracked_map_icons(viewer, "Main")
    mm.colour_tracked_map_icons(viewer, None)
    assert mm.tracked_map_icons(viewer) == [] and mm.material_of(stale) is None
stale.SpriteMaterial.ObjectFlags, stale.ObjectFlags = 0, 0x8000
assert mm.material_of(stale) is None
stale.ObjectFlags, stale.SpriteMaterial.gone, stale.SpriteMaterial.times = 0, False, 0

# It only repaints when something changed, or every few seconds in case the game took the picture back
mm.State.painted, mm.State.repaint_at = {}, 0
for _ in range(5):
    mm.colour_tracked_map_icons(viewer, "Main")
assert stale.SpriteMaterial.times == 1 and stale.now == "Main tracked"
viewer.bShowingZoneMap = not viewer.bShowingZoneMap
mm.colour_tracked_map_icons(viewer, "Main")
assert stale.SpriteMaterial.times == 2
stale.now = "game's own"
clock[0] += mm.REPAINT_SECONDS
mm.colour_tracked_map_icons(viewer, "Main")
assert stale.SpriteMaterial.times == 3 and stale.now == "Main tracked"
viewer.bShowingZoneMap = False

# The marker pictures stay loaded, and one that's being destroyed is loaded again
keepers, loads = [], []
u.construct_object = lambda cls, outer, name, flags: keepers.append(NS(ReferencedObjects=[], kind=(cls, flags))) or keepers[-1]
u.find_class = lambda _n: NS(ClassDefaultObject=NS(
    ImportFileAsTexture2D=lambda _pc, path: loads.append(path) or NS(ObjectFlags=0)))
exec(compile(source[source.index("def keep_loaded(") : source.index("def colour(")], "pictures", "exec"), mm.__dict__)
mm.attempt = lambda _name, function, *args: function(*args)
first = mm.texture("Main")
assert mm.texture("Main") is first and len(loads) == 1
assert keepers[0].kind == ("ObjectReferencer", 0x80) and keepers[0].ReferencedObjects == [first]
first.ObjectFlags = 0x8000
assert mm.texture("Main") is not first and len(loads) == 2 and len(keepers) == 1
mm.attempt = lambda *_a: None
mm.hide_dlc.value = False
assert mm.hidden_offer_ids() == set()

# Your arrow, on a new map with the game's own sizes
now_set, writes = {"Player Icon Minimap Size": 12.0, "Player Icon Scale Min": 7.0, "Player Icon Scale Max": 20.0}, []
u.find_object = lambda *_a: "settings"
u.find_class = lambda _n: NS(ClassDefaultObject=NS(
    GetScalarParameterValue=lambda _pc, _c, name: now_set[name],
    SetScalarParameterValue=lambda _pc, _c, name, x: (writes.append(name), now_set.__setitem__(name, x))))
for _ in range(3):
    mm.size_arrow(pc, 2.0)
assert len(writes) == 3 and now_set["Player Icon Scale Min"] == 14 and now_set["Player Icon Scale Max"] == 40
assert abs(now_set["Player Icon Minimap Size"] - 16.8) < 0.01
mm.size_arrow(pc, 1.0)
assert list(now_set.values()) == [12, 7, 20], "the game's sizes when turned off"

# The minimap and the big map have a camera each, and an icon belongs to one of them. Opening and
# closing the map has to move it, even if the game's own function only adds it to the list.
for game_moves_it in (True, False):
    big, mini = NS(Name="big"), NS(Name="mini")
    mesh = NS(OwningSceneCapture=mini, bVisible=True)
    mesh.SetOwningSceneCapture = lambda c, m=mesh: setattr(m, "OwningSceneCapture", c)
    numbers, added = {"Minimap Active": 1, "Icon Size Scale": 1.8}, []
    made = NS(StaticMesh=mesh, ObjectFlags=0, SpriteMaterial=NS(
                  SetScalarParameterValue=numbers.__setitem__, K2_GetScalarParameterValue=numbers.get, ObjectFlags=0),
              K2_GetActorLocation=lambda: NS(X=0.0, Y=0.0, Z=0.0))

    def add(actor, moves=game_moves_it, big=big, mini=mini, added=added):
        camera = big if view.bShowingZoneMap else mini
        added.append(camera.Name)
        if moves:
            actor.StaticMesh.OwningSceneCapture = camera

    view = NS(SceneCapture_MainView=big, SceneCapture_MiniMap=mini, bShowingZoneMap=False,
              bShowingMiniMap=True, IsViewingCurrentLevel=lambda: True, AddActorToZoneMapView=add,
              MapStaticMissionIcons=[], MapDynamicMissionIcons=[],
              MinimapSpringArm=NS(TargetArmLength=5000.0))
    mm.State.markers = {"a": mm.Marker("Side", Weak(None), 0.0, map_icon=Weak(made))}
    for _ in range(3):
        mm.update_map(view)
    assert mesh.OwningSceneCapture is mini and added == ["mini"], "once, while playing"
    for _ in range(2):
        added.clear()
        view.bShowingZoneMap, view.bShowingMiniMap = True, False
        for _ in range(3):
            mm.update_map(view)
        assert mesh.OwningSceneCapture is big and added == ["big"], "once, on the big map"
        assert numbers["Minimap Active"] == 0
        view.bShowingZoneMap = False
        mm.update_map(view)
        assert mesh.OwningSceneCapture is big, "neither map is showing yet"
        view.bShowingMiniMap = True
        for _ in range(3):
            mm.update_map(view)
        assert mesh.OwningSceneCapture is mini and added == ["big", "mini"], "and back again"
        assert numbers["Minimap Active"] == 1
    # Driving zooms the minimap out 4 times, and the marker gets a bit smaller, not 4 times. The big map isn't affected.
    view.MinimapSpringArm.TargetArmLength = 20000.0
    mm.update_map(view)
    assert abs(numbers["Icon Size Scale"] - 7.2 * mm.logic.shrink(4)) < 0.01
    view.bShowingZoneMap, view.bShowingMiniMap = True, False
    mm.update_map(view)
    assert numbers["Icon Size Scale"] == 1.8
mm.State.markers = {}

print("Mission Markers timing, sizes, colours and minimap: all checks passed")
