"""Runs lucky_slots against fake slot machines, with the real machines' odds."""

import importlib
import random
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, logs = [], []


class Block:
    pass


u = types.ModuleType("unrealsdk")
u.logging = NS(info=logs.append, error=errors.append)
h = types.ModuleType("unrealsdk.hooks")
h.Type, h.Block = NS(PRE=0, POST=1), Block
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
ls = importlib.import_module("lucky_slots")
FIELDS = [NS(Name="PrizeType_24_D76B"), NS(Name="PrizeItemPool_25_A315")]
VAULT_LINE = [(60, 0, None), (18, 2, "Eridium3"), (5, 2, "Artifact"), (1, 2, "Gun_Legendary"),
              (0.5, 2, "Shield_Legendary"), (0.5, 2, "GrenadeMod_Legendary")]


class Machine:
    """Calls go through the hooks, as in the game."""

    def __init__(self, table):
        self.table, self.reels, self.Prize = table, [], None

    def Play_GetResults(self):
        if ls.on_draw(self, None, None, None) is Block:
            return
        _, kind, pool = random.choices(self.table, [row[0] for row in self.table])[0]
        self.Prize = NS(_type=NS(_properties=lambda: FIELDS), PrizeType_24_D76B=kind,
                        PrizeItemPool_25_A315=NS(Name=pool) if pool else None)
        self.OnRep_Prize()

    def OnRep_Prize(self):
        if ls.on_reels_start(self, None, None, None) is not Block:
            pool = self.Prize.PrizeItemPool_25_A315
            self.reels.append(pool.Name if pool else None)


random.seed(3)
machine = Machine(VAULT_LINE)
for _ in range(300):
    machine.Play_GetResults()
assert len(machine.reels) == 300, "the reels start exactly once per play"
assert all("Legendary" in name for name in machine.reels)
assert len(set(machine.reels)) == 3, "every kind of legendary still comes up"

# A mission's own table without legendaries: never a grenade or nothing, and it doesn't hang
ls.MOST_SECONDS = 0.02
odd = Machine([(80, 0, None), (10, 1, None), (10, 2, "Eridium1")])
odd.Play_GetResults()
assert odd.reels == ["Eridium1"]
hopeless = Machine([(1, 0, None)])
ls.MOST_DRAWS = 200
hopeless.Play_GetResults()
assert hopeless.reels == [None] and not errors

# If something breaks, the machine still works normally
real, ls.read_prize = ls.read_prize, lambda _m: {}
machine.reels.clear()
machine.Play_GetResults()
assert len(machine.reels) == 1 and len(errors) == 1 and not ls.State.drawing
print("Lucky Slots: all checks passed")
