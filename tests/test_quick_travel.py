"""Runs quick_travel, and Map Reveal's opening zoom, against a fake game."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, logs, clock = [], [], [100.0]


class Weak:
    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return self.obj


class Block:
    pass


def option(name, value, *_args, **_kw):
    return NS(value=value)


u = types.ModuleType("unrealsdk")
u.logging = NS(info=logs.append, error=errors.append)
h = types.ModuleType("unrealsdk.hooks")
h.Type, h.Block = NS(PRE=0, POST=1), Block
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.keybind = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.BoolOption = b.SliderOption = option
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}

# ---- Quick Travel
place, defaults, trip = [0.0, 0.0], NS(Duration=6.5), [None]


def continue_script(step):
    assert step == 15
    if trip[0]:
        place[:], trip[0] = trip[0], None


effect = NS(ExecuteUbergraph_Action_TeleportEffects=continue_script)
zane = NS(TeleportAction=NS(ClassDefaultObject=defaults), K2_GetActorLocation=lambda: NS(X=place[0], Y=place[1]))
pc = NS(Pawn=zane)
zane.Controller = pc
qt = importlib.import_module("quick_travel")
qt.time = NS(monotonic=lambda: clock[0])


def frames(seconds):
    for _ in range(int(seconds / 0.05)):
        clock[0] += 0.05
        qt.on_draw_hud(None, None, None, None)


begin = lambda who: qt.on_effect_begin(effect, NS(Actor=who), None, None)
frames(1)
assert defaults.Duration == 0.75

assert begin(zane) is Block
trip[0] = [9000.0, 0.0]  # the game sets the trip up just after the effect begins
clock[0] += 0.05
qt.on_draw_hud(None, None, None, None)
assert place == [0.0, 0.0], "not before the trip is ready"
frames(0.4)
assert place == [9000.0, 0.0] and not qt.State.waiting, "moved well before the effect ends"

# Arriving from another map: the effect plays with no trip to make
assert begin(zane) is Block
frames(1)
assert place == [9000.0, 0.0]

# A co-op partner's effect is left alone, and driving doesn't break anything
assert begin(NS(Controller=NS())) is None and not qt.State.waiting
pc.Pawn = NS()
frames(3)
pc.PrimaryCharacter, defaults.Duration = zane, 6.5
frames(3)
assert defaults.Duration == 0.75, "also shortened while driving"
pc.Pawn = zane

# Turned off in the middle of a trip: still arrives, and the game's length is back
begin(zane)
trip[0] = [1.0, 2.0]
qt.on_disable()
assert place == [1.0, 2.0] and defaults.Duration == 6.5

# If something unexpected happens, the game's own effect plays
assert qt.on_effect_begin(effect, NS(), None, None) is None and not qt.State.waiting
assert len(errors) == 1, errors
errors.clear()

# ---- Map Reveal: opening zoom
mr = importlib.import_module("map_reveal")
settings = NS(TargetSpawnScaleValue=20000.0)
viewer = NS(ZoneMapInputData=settings, MaxHeight=126000.0)
pc.SpawnedZoneMap = viewer
opened = lambda: (mr.on_big_map_opening(viewer, None, None, None), settings.TargetSpawnScaleValue)[1]
assert opened() == 126000.0 and opened() == 126000.0
viewer.MaxHeight = 60000.0
assert opened() == 60000.0, "each map has its own furthest zoom"
mr.opening_zoom.value = 50
assert opened() == 40000.0
mr.opening_zoom.value = 0
assert opened() == 20000.0
mr.opening_zoom.value = 100
viewer.MaxHeight = 15000.0
assert opened() == 20000.0, "never closer than normal"
mr.restore_zoom()
assert settings.TargetSpawnScaleValue == 20000.0
assert not errors, errors
print("Quick Travel and opening zoom: all checks passed")
