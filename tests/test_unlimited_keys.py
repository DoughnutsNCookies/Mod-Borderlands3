"""Runs unlimited_keys against a fake wallet."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, given, clock = [], [], [50.0]
wallet = {"GoldenKey": 1, "DiamondKey": 0}

u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: None, error=errors.append)
u.find_object = lambda _cls, path: NS(kind=path.split("InventoryCategory_")[-1], CategoryDisplayName="")
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.BoolOption = lambda _name, value, **_kw: NS(value=value)


def add(amount, key):
    given.append(key.kind)
    wallet[key.kind] += amount


pc = NS(
    PrimaryCharacter=NS(InventoryList=NS(GetCategoryItemQuantity=lambda key: wallet[key.kind])),
    ClientAddPremiumCurrency=add,
)
b.get_pc = lambda possibly_loading=False: pc
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
uk = importlib.import_module("unlimited_keys")
uk.time = NS(monotonic=lambda: clock[0])


def play(seconds):
    for _ in range(int(seconds * 10)):
        clock[0] += 0.1
        uk.on_draw_hud(None, None, None, None)


play(60)
assert wallet == {"GoldenKey": 999, "DiamondKey": 999} and len(given) == 2, wallet
wallet["GoldenKey"] -= 1
play(10)
assert wallet["GoldenKey"] == 998, "using one doesn't trigger it"
wallet["GoldenKey"] = 400
play(5)
assert wallet["GoldenKey"] == 999 and given[-1] == "GoldenKey" and len(given) == 3

uk.diamond_keys.value = False
wallet["DiamondKey"] = 3
play(10)
assert wallet["DiamondKey"] == 3, "each kind can be turned off"
uk.diamond_keys.value = True

# A map loads: it reads 0 for a while, which isn't your real amount
wallet.update(GoldenKey=0, DiamondKey=0)
uk.on_map_loaded(None, None, None, None)
play(8)
wallet.update(GoldenKey=900, DiamondKey=800)
play(20)
assert wallet == {"GoldenKey": 900, "DiamondKey": 800} and len(given) == 3

pc.PrimaryCharacter = None
play(3)
assert not errors, errors
print("Unlimited Keys: all checks passed")
