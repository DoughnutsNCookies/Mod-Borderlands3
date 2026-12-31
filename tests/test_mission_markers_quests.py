"""Checks which quests get markers, with situations read from the real game. The game itself decides
whether a condition is true, so here a condition simply knows."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))


class Weak:
    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return None if getattr(self.obj, "gone", False) else self.obj


asked, world = [], {}


def evaluate(condition, context):
    asked.append(condition)
    assert context is not None
    return condition.true() if callable(condition.true) else condition.true


u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: None, error=print)
u.make_struct = lambda _n, **kw: NS(**kw)
u.find_class = lambda _n: NS(ClassDefaultObject=NS(K2_EvaluateCondition=evaluate))
u.find_all = lambda cls, _exact: world.get(cls, [])
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None


class Option:
    def __class_getitem__(cls, _item):
        return cls

    def __init__(self, _name, value, *_a, **_kw):
        self.value, self.save = value, lambda: None


b.BoolOption = b.HiddenOption = b.SliderOption = Option
b.ObjectFlags = NS(KEEP_ALIVE=0x80)
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
mm = importlib.import_module("mission_markers")


def quest(name):
    return NS(Name=name)


def objective(name, true, invert=False):
    return NS(ObjectiveRef=NS(Mission=quest(name)), bInvertCondition=invert, true=true)


def started(name, true=True):
    return NS(MissionClass=quest(name), bInvertCondition=False, true=true)


def any_of(*parts):
    return NS(Conditions=list(parts), bInvertCondition=False, true=lambda: any(evaluate(p, 1) for p in parts))


def all_of(*parts):
    return NS(Conditions=list(parts), bInvertCondition=False, true=lambda: all(evaluate(p, 1) for p in parts))


spots = iter(range(0, 10**9, 5000))


def marker(path, condition, at=None):
    place = NS(X=float(next(spots) if at is None else at), Y=0.0, Z=0.0)
    return NS(_path_name=lambda: f"Map:PersistentLevel.{path}", IconEnabledCondition=condition, IconData=1,
              WaypointRadius=0, K2_GetComponentLocation=lambda: place)


def entry(name, main=False, set_=None, status=1, station=None):
    details = NS(bPlotCritical=main, TravelStation=station)
    return NS(MissionClass=NS(Name=name, ClassDefaultObject=details), Status=status, ActiveObjectiveSet=set_)


log = NS(TrackedMission=quest("Main"), MissionList=[])
pc = NS(PlayerMissionComponent=NS(MissionPlaythroughs=[log], CachedPlaythroughIndex=0, CachedMissionTracker=None))
mm.State.world = "/game/sanctuary_p"


def showing(*icons, quests=("Main", "Prick")):
    log.MissionList = [entry(q, main=q == "Main") for q in quests]
    world["MissionIconComponent"] = list(icons)
    mm.read_missions(pc)
    mm.find_markers()
    return again()


def again():
    """What the quick check in between finds, without searching the map."""
    return sorted((m.mission, k.split("PersistentLevel.")[-1]) for k, m in mm.wanted_markers().items())


# Just a Prick: 8 needles in one objective, each with its own state. The game knows which are left.
left = {f"Needle{i}": True for i in range(1, 9)}
needles = [marker(n, objective("Prick", lambda n=n: left[n])) for n in left]
later = marker("TurnIn", objective("Prick", False))
left["Needle3"] = left["Needle8"] = False
found = showing(*needles, later)
assert found == [("Prick", f"Needle{i}") for i in (1, 2, 4, 5, 6, 7)], found
left["Needle1"] = False
assert again() == [("Prick", f"Needle{i}") for i in (2, 4, 5, 6, 7)], "picked up: gone at the next check"

# Kinds of condition the mod has never heard of
odd = NS(ObjectiveRef=NS(Mission=quest("Prick")), Weather="rain", bInvertCondition=False, true=True)
odder = all_of(NS(MapTravelID=3, bInvertCondition=False, true=True), objective("Prick", True))
assert showing(marker("A", odd), marker("B", odder)) == [("Prick", "A"), ("Prick", "B")]
odder.Conditions[0].true = False
assert again() == [("Prick", "A")]

# The drop pod matters to many missions: it's for the one whose own part is true
pod = any_of(objective("Old", False), objective("Main", False), started("Prick"), objective("Gold", True))
assert showing(marker("Pod", pod), quests=("Main", "Prick", "Gold")) == [("Gold", "Pod")]
pod.Conditions[3].true = False
assert again() == [("Prick", "Pod")], "started counts if there's nothing more exact"

# The tracked mission is the game's to show. Neither do missions you haven't accepted get one here.
assert showing(marker("M", objective("Main", True)), marker("N", objective("Other", True)), marker("E", any_of())) == []
# "Not yet done" alone doesn't make it that mission's marker
assert showing(marker("I", all_of(objective("Prick", True, invert=True), objective("Main", True)))) == []

# A fight: the marker for the fight, not every place enemies come from
fight, doors = marker("Fight", objective("Prick", True)), [marker(f"Spawner_{i}.Icon", objective("Prick", True)) for i in range(34)]
assert showing(*doors, fight) == [("Prick", "Fight")]
assert len(showing(doors[0])) == 1, "but it's better than nothing"

# It keeps comparing itself with what the game shows for the tracked mission, and says so once if a
# difference lasts
notes = []
mm.log = notes.append
one, two = marker("One", objective("Main", True)), marker("Two", objective("Main", True))
showing(one, two)
icon = lambda place, name="Main": NS(MissionClass=quest(name), IconLocationComponent=Weak(place))
icons = [icon(one), icon(two), NS(MissionClass=None, IconLocationComponent=Weak(two)), icon(marker("AnExit", None))]
pc.PlayerMissionComponent.CachedMissionTracker = NS(ActiveIcons=icons)
for _ in range(20):
    mm.compare_with_game()
assert notes == []
del icons[1]
for _ in range(3):  # the game is just a moment behind
    mm.compare_with_game()
icons.append(icon(two))
for _ in range(20):
    mm.compare_with_game()
assert notes == []
two.IconEnabledCondition.true = False
for _ in range(20):
    mm.compare_with_game()
assert notes == ["differs from the game for Main: only here [], only there ['Two']"], notes
pc.PlayerMissionComponent.CachedMissionTracker = None

# Only markers that mention your missions are asked about, so checking often costs little
crowd = [marker(f"X{i}", objective(f"Other{i}", True)) for i in range(300)]
showing(*crowd, needles[1])
asked.clear()
assert again() == [("Prick", "Needle2")] and len(asked) <= 3, len(asked)

# A character who left
who = marker("Tannis", objective("Prick", True))
assert showing(who) == [("Prick", "Tannis")]
who.gone = True
assert again() == []

# A mission on another map: its character moves, and the last place that applies is now
stop = lambda name: NS(StationMapName=f"/Game/{name}_P", Class=NS(Name="FastTravelStationData"))
moved = [False]
ava = NS(Class=NS(Name="MissionLocationData"), DefaultStation=stop("Start"), MissionLocations=[
    NS(TravelStation=stop("Second"), StationCondition=NS(true=True)),
    NS(TravelStation=stop("Third"), StationCondition=NS(true=lambda: moved[0])), NS(TravelStation=None, StationCondition=None)])
away = NS(Name="Set", bOutOfMapWaypoints=True, StationOverride=None)
log.MissionList = [entry("Main", True), entry("Ava", set_=away, station=ava), entry("Done", status=2, set_=away)]
mm.read_missions(pc)
assert mm.State.missions["Ava"].target_map == "/Game/Second_P" and "Done" not in mm.State.missions
moved[0] = True
mm.read_missions(pc)
assert mm.State.missions["Ava"].target_map == "/Game/Third_P"
world["MissionIconComponent"] = []
mm.find_markers()
mm.State.links = [("ToThird", "/Game/Sanctuary_P", "/Game/Third_P")]
mm.State.exits = {"ToThird": Weak(marker("Exit", None))}
assert again() == [("Ava", "Ava at ToThird")]
print("Mission Markers quests: all checks passed")
