"""Runs tougher_enemies against a fake game."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, infos, clock, loaded, searches = [], [], [10.0], {}, []


def fresh(path):
    # As in the game: the health comes from a formula, multiplied by this scale
    return NS(Name=path.split(".")[-1], BaseMaxValue=NS(BaseValueConstant=0.0, BaseValueScale=1.0))


def find_object(kind, path):
    assert kind == "GameResourcePoolData"
    searches.append(path)
    if path not in loaded:
        raise ValueError(f"Couldn't find object '{path}'")
    return loaded[path]


class WeakPointer:
    """Empty once the game has thrown the object away."""

    def __init__(self, obj):
        self.obj = obj

    def __call__(self):
        return self.obj if any(o is self.obj for o in loaded.values()) else None


class SpinnerOption:
    def __init__(self, name, value, choices, wrap=False, *, description=""):
        assert value in choices and description
        self.value, self.choices = value, choices


u = types.ModuleType("unrealsdk")
u.logging = NS(info=infos.append, error=errors.append)
u.find_object = find_object
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = WeakPointer
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.SpinnerOption = SpinnerOption
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
te = importlib.import_module("tougher_enemies")
te.time = NS(monotonic=lambda: clock[0])


def play(seconds):
    for _ in range(int(seconds / 0.02)):
        clock[0] += 0.02
        te.on_draw_hud(None, None, None, None)


scales = lambda: [loaded[p].BaseMaxValue.BaseValueScale for p in te.POOLS if p in loaded]
player = "/Game/GameData/ResourcePools/ResourcePool_Health.ResourcePool_Health"
clone = "/Game/PlayerCharacters/Operative/DigiClone/ResourcePool_DigiClone_Health.ResourcePool_DigiClone_Health"

te.on_enable()
play(3)
assert not errors and not infos, "nothing is loaded yet"

loaded |= {p: fresh(p) for p in (*te.POOLS, player, clone)}
play(2)
assert len(te.POOLS) == 5 and scales() == [10.0] * 5, "every kind of health bar, 10x to start with"
assert all(loaded[p].BaseMaxValue.BaseValueScale == 1.0 for p in (player, clone)), "you stay the same"
assert len(infos) == 1

searches.clear()
play(60)
assert scales() == [10.0] * 5, "never multiplied twice"
assert len(infos) == 1 and not searches, "quiet once it's done"

for choice in te.health.choices:
    te.health.value = choice
    play(1.1)
    assert scales() == [float(choice[:-1])] * 5, choice
te.health.value = "10x"
play(1.1)

loaded[te.POOLS[0]] = fresh(te.POOLS[0])  # another map: the game loaded a new copy
play(1.1)
assert scales() == [10.0] * 5

del loaded[te.POOLS[4]]
play(5)
assert scales() == [10.0] * 4 and not errors, "a missing pool is no problem"
loaded[te.POOLS[4]] = fresh(te.POOLS[4])

te.on_disable()
assert scales() == [1.0] * 5, "back to normal at once"
te.on_enable()
play(0.1)
assert scales() == [10.0] * 5

te.set_scale, real = lambda _s: 1 / 0, te.set_scale
play(5)
assert len(errors) == 1, "an error is logged, not repeated every frame"
te.set_scale = real
play(10)
assert scales() == [10.0] * 5
print("ok")
