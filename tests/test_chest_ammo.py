"""Runs chest_ammo against copies of the game's loot lists."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, logs, searches = [], [], []


class Weak:
    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return None if getattr(self.obj, "gone", False) else self.obj


tables, clock = [], [100.0]


def find_all(cls, _exact):
    searches.append(cls)
    return tables


u = types.ModuleType("unrealsdk")
u.logging = NS(info=logs.append, error=errors.append)
u.find_all, u.find_class = find_all, lambda name: name
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.get_pc = lambda: pc
b.SliderOption = lambda _name, value, *_a, **_k: NS(value=value)
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
ca = importlib.import_module("chest_ammo")
ca.time = NS(monotonic=lambda: clock[0])


def item(balance=None, pool=None, scale=1.0):
    return NS(InventoryBalanceData=balance and NS(Name=balance), ItemPoolData=pool, Weight=NS(BaseValueScale=scale))


def ammo(*kinds, scale=1.0):
    return [item(f"DA_InventoryBalance_Ammo_{k}", scale=scale) for k in kinds]


def pool(name, *items):
    return NS(Name=name, _path_name=lambda: f"/Game/{name}", BalancedItems=list(items))


def setup(*pools):
    return NS(ItemAttachments=[NS(ItemPool=p) for p in pools])


guns = pool("Guns", item("InvBalD_Gun"))
crate = pool("AmmoCrate", item("DA_InventoryBalance_Health"), item(pool=guns, scale=0.2), *ammo("AssaultRifle", "Shotgun", "SniperRifle", "Pistol"))
nested = pool("Ammo", *ammo("Shotgun", "SMG", scale=0.5))
flaps = pool("Flaps", item(pool=nested), item("Cash"))
flaps.BalancedItems.append(item(pool=flaps))  # a list inside itself mustn't hang
only_smg = pool("OnlySMG", *ammo("SMG"))
enemies = pool("Ammo_Need", *ammo("Shotgun", "SMG"))  # not in any container
tables += [
    NS(DefaultLoot=[setup(crate, None)], DefaultIncludedLootLists=[]),
    NS(DefaultLoot=[setup(only_smg)], DefaultIncludedLootLists=[None, NS(LootData=[setup(flaps)])]),
]


def weapon(kind):
    parts = [NS(AmmoTypeData=NS(Name=f"AmmoType_{k}")) if k else None for k in (kind if isinstance(kind, tuple) else (kind,))]
    return NS(CurrentUseModeIndex=0, GetUseModeComponentByClass=lambda _c, mode: parts[mode])


hand = NS(weapon=weapon("Shotgun"))
levels = [1, 2]


def carrying(kind, now, most):
    return NS(ResourcePoolData=kind and NS(Name=kind), CurrentValue=now, MaxValue=NS(Value=most))


bag = {
    kind: carrying(f"ResourcePool_Ammo_{kind}", 10, most)
    for kind, most in (("Shotgun", 80), ("SMG", 360), ("Sniper", 48), ("Pistol", 200), ("AssaultRifle", 280), ("Grenade", 30), ("Heavy", 12))
}
others = [carrying("ResourcePool_Health", 0, 100), carrying(None, 0, 1), carrying("ResourcePool_Ammo_Eridium", 0, 0)]
body = NS(GetActiveWeapon=lambda _slot: hand.weapon, ResourcePoolComponent=NS(ResourcePools=[*bag.values(), *others]))
pc = NS(PrimaryCharacter=body, Outer=NS(Outer=NS(Levels=levels)))


def play(seconds):
    for _ in range(int(seconds * 10)):
        clock[0] += 0.1
        ca.on_draw_hud(None, None, None, None)
    assert not errors, errors


def scales(p):
    return [i.Weight.BaseValueScale for i in p.BalancedItems]


play(10)
assert scales(crate) == [1, 0.2, 1, 20, 1, 1], "only the shotgun ammo, not health or guns"
assert scales(nested) == [10, 0.5], "also in a list inside another, from its own normal odds"
assert scales(only_smg) == [1] and scales(enemies) == [1, 1] and scales(flaps) == [1, 1, 1]
assert len(searches) == 2

# Switching weapons moves it, and never adds up
for kind, expected in (("Sniper", [1, 0.2, 1, 1, 20, 1]), ("AssaultRifle", [1, 0.2, 20, 1, 1, 1]), ("Shotgun", [1, 0.2, 1, 20, 1, 1])):
    hand.weapon = weapon(kind)
    play(1)
    assert scales(crate) == expected, kind
play(300)
assert len(searches) == 2, "doesn't search the whole game while nothing changes"

# Another part of the map loads: the raised odds aren't taken for the normal ones
levels.append(3)
play(20)
assert scales(crate)[3] == 20 and scales(nested) == [10, 0.5] and len(searches) == 4

# A gun with two kinds of ammo: the mode you're using
hand.weapon = weapon(("Pistol", "SMG"))
play(1)
assert scales(crate)[5] == 20
hand.weapon.CurrentUseModeIndex = 1
play(1)
assert scales(crate)[5] == 1 and scales(nested) == [0.5, 10]

# No ammo, no weapon, or an ammo no container has: everything is normal
for held in (weapon(None), None, weapon("Eridium")):
    hand.weapon = held
    play(1)
    assert scales(crate) == [1, 0.2, 1, 1, 1, 1] and scales(nested) == [0.5, 0.5]

# Full: the kind you're lowest on for its size (SMG 10 of 360), then back once you've used some
hand.weapon = weapon("Shotgun")
bag["Shotgun"].CurrentValue = 80
play(1)
assert scales(nested) == [0.5, 10] and scales(crate) == [1, 0.2, 1, 1, 1, 1]
bag["SMG"].CurrentValue = 360
play(1)
assert scales(crate) == [1, 0.2, 20, 1, 1, 1], "10 of 280 is lower than 10 of 200 or 48"
bag["AssaultRifle"].CurrentValue = 280
bag["Sniper"].CurrentValue = 1
play(1)
assert scales(crate) == [1, 0.2, 1, 1, 20, 1], "sniper ammo has another name in the lists"
bag["Shotgun"].CurrentValue = 79
play(1)
assert scales(crate) == [1, 0.2, 1, 20, 1, 1]

# Never grenades, and only kinds that containers have
low = {"Shotgun": 1.0, "Grenade": 0.0, "Heavy": 0.0, "Pistol": 0.5}
assert ca.wanted_ammo("Shotgun", low, {"Shotgun", "Grenade", "Pistol"}) == "Pistol"
assert ca.wanted_ammo("Shotgun", low, {"Shotgun", "Heavy", "Pistol"}) == "Heavy"
assert ca.wanted_ammo("Shotgun", {"Shotgun": 1.0, "Pistol": 1.0}, {"Shotgun", "Pistol"}) == "Shotgun", "all full"
assert ca.wanted_ammo(None, low, {"Pistol"}) is None

# The setting, and turning it off
ca.more_likely.value = 3
play(1)
assert scales(crate)[3] == 3
ca.on_disable()
assert scales(crate) == [1, 0.2, 1, 1, 1, 1] and scales(nested) == [0.5, 0.5]
ca.on_enable()
play(10)
assert scales(crate)[3] == 3

# The game has unloaded a list
crate.gone = True
hand.weapon = weapon("SMG")
bag["SMG"].CurrentValue = 10
play(1)
assert scales(nested) == [0.5, 1.5]
pc = None
play(1)
print("Chest Ammo: all checks passed")
