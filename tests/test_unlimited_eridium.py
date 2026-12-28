"""Runs unlimited_eridium against a fake wallet."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, given, clock = [], [], [50.0]
wallet = {"eridium": 232, "money": 11160}

u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: None, error=errors.append)
u.find_object = lambda _cls, path: "eridium" if path.endswith("InventoryCategory_Eridium") else None
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None


def add(amount, kind):
    given.append(amount)
    wallet[kind] += amount


zane = NS(InventoryList=NS(GetCategoryItemQuantity=lambda kind: wallet[kind]))
pc = NS(PrimaryCharacter=zane, ServerAddCurrency=add)
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
ue = importlib.import_module("unlimited_eridium")
ue.time = NS(monotonic=lambda: clock[0])


def play(seconds):
    for _ in range(int(seconds * 10)):
        clock[0] += 0.1
        ue.on_draw_hud(None, None, None, None)


play(5)
assert wallet == {"eridium": 100_000, "money": 11160} and len(given) == 1, wallet
play(60)
assert len(given) == 1, "leaves you alone while you have plenty"

wallet["eridium"] -= 30_000
play(10)
assert wallet["eridium"] == 70_000, "spending normally doesn't trigger it"
wallet["eridium"] -= 69_990
play(5)
assert wallet["eridium"] == 100_000

# A map loads: it reads 0 for a while, which isn't your real amount
wallet["eridium"] = 0
ue.on_map_loaded(None, None, None, None)
play(8)
wallet["eridium"] = 90_000
play(20)
assert wallet["eridium"] == 90_000 and len(given) == 2

# No character yet
pc.PrimaryCharacter = None
play(3)
b.get_pc = ue.get_pc = lambda possibly_loading=False: None
play(3)
assert not errors, errors
print("Unlimited Eridium: all checks passed")
