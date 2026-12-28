"""Runs unlimited_boost against a fake game."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, clock = [], [10.0]


def actor(name, vehicle=False, parent=None, fuel=None):
    boost = None
    if fuel is not None:
        # As in the game: health comes first, then boost
        health, tank = (NS(CurrentValue=v, MaxValue=NS(Value=100.0)) for v in (50.0, fuel))
        boost = NS(BoostPool=NS(PoolIndexInManager=1, PoolManager=NS(ResourcePools=[health, tank])))
    kind = NS(Name=name, _inherits=lambda c: vehicle and c == "OakVehicle")
    return NS(Name=name, Class=kind, BoostComponent=boost, GetAttachParentActor=lambda: parent)


fuel_of = lambda v: v.BoostComponent.BoostPool.PoolManager.ResourcePools[1]
health_of = lambda v: v.BoostComponent.BoostPool.PoolManager.ResourcePools[0].CurrentValue
u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: None, error=errors.append)
u.find_class = lambda n: n
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
pc = NS(Pawn=None)
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
ub = importlib.import_module("unlimited_boost")
ub.time = NS(monotonic=lambda: clock[0])


def play(seconds, burn=(), rate=40.0):
    """Runs the game, with these vehicles boosting. Returns the lowest the first tank got."""
    lowest = 100.0
    for _ in range(int(seconds / 0.01)):
        clock[0] += 0.01
        for v in burn:
            fuel_of(v).CurrentValue = max(fuel_of(v).CurrentValue - rate * 0.01, 0.0)
        if burn:
            lowest = min(lowest, fuel_of(burn[0]).CurrentValue)
        ub.on_draw_hud(None, None, None, None)
    return lowest


car, truck, enemy = (actor(n, True, fuel=30.0) for n in ("Outrunner", "Technical", "Enemy"))
play(1)  # still loading
pc.Pawn = actor("zane")
play(1)
assert fuel_of(car).CurrentValue == 30.0, "empty vehicles are left alone"
pc.Pawn = car
play(0.2)
assert fuel_of(car).CurrentValue == 100.0
assert play(20, burn=[car, enemy]) > 90, "never runs low"
assert fuel_of(enemy).CurrentValue == 0.0, "enemies still run out"
pc.Pawn = actor("zane", parent=truck)
play(0.2)
assert fuel_of(truck).CurrentValue == 100.0, "works from a passenger seat"
pc.Pawn = actor("NoBooster", True)
play(1)
pc.Pawn = new = actor("New", True, fuel=10.0)
new.BoostComponent.BoostPool.PoolIndexInManager = -1
play(1)
assert fuel_of(new).CurrentValue == 10.0, "waits until the vehicle is set up"
assert health_of(car) == 50.0, "only boost is refilled"
assert not errors, errors
print("Unlimited Boost: all checks passed")
