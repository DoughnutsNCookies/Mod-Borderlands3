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


class Weak:
    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return self.obj


u = types.ModuleType("unrealsdk")
u.logging = NS(info=logs.append, error=errors.append, warning=logs.append)
h = types.ModuleType("unrealsdk.hooks")
h.Type, h.Block = NS(PRE=0, POST=1), Block
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda **_kw: None
b.SpinnerOption = lambda _name, value, choices, *_a, **_kw: NS(value=value, choices=choices)
b.GroupedOption = lambda name, children: NS(name=name, children=children)
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
ls = importlib.import_module("lucky_slots")
FIELDS = [NS(Name="PrizeType_24_D76B"), NS(Name="PrizeItemPool_25_A315")]
VAULT_LINE = [(60, 0, None), (18, 2, "LootDef_SlotMachine_Eridium3"), (5, 2, "LootDef_SlotMachine_VaultLine_Artifact"),
              (1, 2, "LootDef_SlotMachine_VaultLine_Gun_Legendary"), (0.5, 2, "LootDef_SlotMachine_VaultLine_Shield_Legendary"),
              (0.5, 2, "LootDef_SlotMachine_VaultLine_GrenadeMod_Legendary")]


class Machine:
    """Calls go through the hooks, as in the game."""

    def __init__(self, table, name="Table_SlotMachinePrizes_VaultLine"):
        self.table, self.reels, self.Prize = table, [], None
        self.BalanceState = NS(GameStage=19)
        self.SlotMachinePrizes, self.Class = NS(Name=name), NS(Name="BPIO_SlotMachine_C")

    def Play_GetResults(self):
        if ls.on_draw(self, None, None, None) is Block:
            return
        _, kind, pool = random.choices(self.table, [row[0] for row in self.table])[0]
        self.Prize = NS(_type=NS(_properties=lambda: FIELDS), PrizeType_24_D76B=kind,
                        PrizeItemPool_25_A315=NS(Name=pool) if pool else None)
        if pool and "Artifact" in pool:  # as the real one: it only ever goes up
            self.BalanceState.GameStage = max(self.BalanceState.GameStage, 27)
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
assert machine.BalanceState.GameStage == 19, "the prizes it passed over don't change the level"

# Choosing a prize for this machine
for choice, ending in (("Legendary gun", "VaultLine_Gun_Legendary"), ("Artifact", "Artifact"), ("Legendary shield", "Shield_Legendary")):
    assert choice in ls.vault_line.choices
    ls.vault_line.value = choice
    machine.reels.clear()
    for _ in range(30):
        machine.BalanceState.GameStage = 19  # the real one does this when you play it
        machine.Play_GetResults()
    assert len(machine.reels) == 30 and all(name.endswith(ending) for name in machine.reels), choice
assert machine.BalanceState.GameStage == 19
ls.vault_line.value = "Artifact"
machine.Play_GetResults()
assert machine.BalanceState.GameStage == 27, "an artifact still has the game's own minimum"
ls.vault_line.value = ls.NORMAL_LUCK
machine.reels.clear()
for _ in range(400):
    machine.Play_GetResults()
assert 180 < machine.reels.count(None) < 320, "normal luck is the game's own"
ls.vault_line.value = "Any legendary"

# Every choice is a prize that machine really has, by the names in the real game
REAL = {
    "ClapTrap": "ClapTrap_ClassMod_Legendary ClapTrap_PlayerSkin ClapTrap_PlayerHead ClapTrap_RoomDecoration Eridium3 Cash3",
    "LootBoxer": "LootBoxer_GunLegendary LootBoxer_GunETech LootBoxer_WeaponSkin LootBoxer_WeaponTinket Eridium3 Cash3",
    "VaultLine": "VaultLine_Gun_Legendary VaultLine_Shield_Legendary VaultLine_GrenadeMod_Legendary VaultLine_Artifact Eridium3",
    "HiJinx": "TinkHijinx_Shield_Legendary TinkHijinx_GrenadeMod_Legendary Cash3",
}
for table, names in REAL.items():
    for choice, ending in ls.PRIZES[table].items():
        assert any(f"LootDef_SlotMachine_{n}".endswith(ending) for n in names.split()), (table, choice)

# A mission's own table without legendaries: never a grenade or nothing, and it doesn't hang
ls.MOST_SECONDS = 0.02
odd = Machine([(80, 0, None), (10, 1, None), (10, 2, "Eridium1")])
odd.Play_GetResults()
assert odd.reels == ["Eridium1"]
hopeless = Machine([(1, 0, None)])
ls.MOST_DRAWS = 200
hopeless.Play_GetResults()
assert hopeless.reels == [None] and not errors

# One exact item: it's the only thing in that machine's box, and nothing else in the game changes
def entry(pool=None, item=None):
    return NS(ItemPoolData=pool, InventoryBalanceData=item, ResolvedInventoryBalanceData=item, Weight=NS(BaseValueConstant=1, BaseValueScale=1))


def contents(pool):
    """What the game could pick from this list."""
    found = []
    for e in pool.BalancedItems:
        if e.Weight.BaseValueConstant * e.Weight.BaseValueScale > 0:
            found += contents(e.ItemPoolData) if e.ItemPoolData else [e.ResolvedInventoryBalanceData]
    return found


people = ("Gunner", "Beastmaster", "Operative", "Siren")
shared = NS(Name="ItemPool_ClassMods_05_Legendary", BalancedItems=[entry(NS(BalancedItems=[entry(item=p)])) for p in people])
box = NS(Name="LootDef_SlotMachine_ClapTrap_ClassMod_Legendary",
         DefaultLoot=[NS(ItemAttachments=[NS(ItemPool=shared), NS(ItemPool=None)])])
inside = lambda: contents(box.DefaultLoot[0].ItemAttachments[0].ItemPool)
u.construct_object = lambda _cls, _outer, name, template_obj: NS(
    Name=name, BalancedItems=[entry(e.ItemPoolData, e.InventoryBalanceData) for e in template_obj.BalancedItems])
installed = [True]


def makers(row):
    least = lambda: NS(BaseValueConstant=1, DataTableValue=NS(RowName=row))
    return [NS(GameStageWeight=NS(MinGameStage=least()), ManufacturerData=NS(MinGameStage=least()))]


def level(item):
    maker = item.Manufacturers[0]
    both = {(x.BaseValueConstant, x.DataTableValue.RowName) for x in (maker.GameStageWeight.MinGameStage, maker.ManufacturerData.MinGameStage)}
    assert len(both) == 1, "the item and its maker"
    return both.pop()


class Item:
    """Seein' Dead's parts, in the game's order."""

    def __init__(self):
        stats = "WeaponDamage FireRate CritDamage Accuracy AreaDamage".split()
        kinds = [["Character"], ["Seein"], ["Rarity"], [f"ClassMod_Part_Stat_Primary_{s}" for s in stats],
                 [f"ClassMod_Part_Stat_Secondary_{s}" for s in reversed(stats)],
                 [f"ClassMod_Part_Skill_Operative_{s}_dlc1" for s in ("ViolentViolence", "Donnybrook", "PlayingDirty") for _ in range(5)]]
        toc, parts = [], []
        for names in kinds:
            toc.append(NS(StartIndex=len(parts), NumParts=len(names)))
            parts += [NS(PartData=NS(Name=name)) for name in names]
        self.Manufacturers = makers("Operative")
        self.RuntimePartList = NS(PartTypeTOC=[*toc, NS(StartIndex=-1, NumParts=0)], AllParts=parts)
        self.PartSetData = NS(ActorPartLists=[
            NS(bCanSelectMultipleParts=k in (3, 5), MultiplePartSelectionRange=NS(Min={3: 2, 5: 5}.get(k, 0), Max={3: 2, 5: 5}.get(k, 0)))
            for k in range(len(kinds))])

    def __repr__(self):
        return "Seein' Dead"

    def roll(self):
        """As the game does it: the odds don't matter, and no part is picked twice."""
        picked = []
        for kind, count in ((3, 2), (4, 1), (5, 5)):
            t_ = self.RuntimePartList.PartTypeTOC[kind]
            some = random.sample(self.RuntimePartList.AllParts[t_.StartIndex : t_.StartIndex + t_.NumParts], count)
            picked += sorted(x.PartData.Name.removeprefix("ClassMod_Part_") for x in some)
        return picked

    def layout(self):
        r_ = self.RuntimePartList
        return [x.PartData.Name for x in r_.AllParts], [(x.StartIndex, x.NumParts) for x in r_.PartTypeTOC], level(self)


ITEM = Item()
normal = ITEM.layout()


def find_object(_cls, path):
    if not installed[0]:
        raise ValueError(path)
    if path.endswith(".InvBalD_CM_Operative_DLC1"):
        return ITEM
    return GEAR.setdefault(path, Gear(path))


GEAR = {}


class Ability:
    Class = NS(Name="InventoryAbilityAspectData")

    def __init__(self, of):
        self.of = of


class Pickup:
    def __init__(self, item):
        self.CachedInventoryBalanceComponent = NS(
            InventoryBalanceData=item, InventoryData="gun", ManufacturerData="maker", GameStage=19, PartList=["body", "grip"],
            GenericPartList=[], AbilityAspects=["own"], UIStats="card")


class Gear:
    """One of the items to pick: the parts its rolls ask for among others, in no useful order."""

    def __init__(self, path):
        self.path, self.Name = path, path.rsplit(".", 1)[1]
        assert path.startswith("/Game/") and path.rsplit("/", 1)[1].count(".") == 1
        name, brand = next(
            (n, br) for items in ls.ITEMS.values() for n, p in items.items() for br in ls.BRANDS
            if path.startswith(p.format(br) + "."))
        self.rolls = {k: [x.format(brand) for x in v] for k, v in ls.PARTS[name].items()}
        toc, parts, lists = [], [], []
        for kind in range(16):
            wanted = self.rolls.get(kind, [])
            names = ["None", "Other_A", *reversed(wanted), "Other_B", "None"] if wanted else ["Fixed"]
            toc.append(NS(StartIndex=len(parts), NumParts=len(names)))
            parts += [NS(PartData=None if x == "None" else NS(Name=x)) for x in names]
            many = len(wanted) > 1
            lists.append(NS(bCanSelectMultipleParts=many, MultiplePartSelectionRange=NS(Min=1 if many else 0, Max=3 if many else 0)))
        self.RuntimePartList, self.PartSetData = NS(PartTypeTOC=toc, AllParts=parts), NS(ActorPartLists=lists)
        self.Manufacturers = makers("Artifacts")
        self.anointment = ls.ANOINTMENTS.get(name, ls.SNTNL_CRYO)
        extras = [] if name in ls.ITEMS["Artifact"] or name == "Ghast Call" else [None, "GPart_Beast", self.anointment, "GPart_Siren"]
        self.RuntimeGenericPartList = NS(PartList=[
            NS(PartData=NS(Name=x, AspectList=[None, NS(Class=NS(Name="Other")), Ability(x)]) if x else None) for x in extras])

    def roll(self):
        r_, picked = self.RuntimePartList, {}
        for k in self.rolls:
            t_, limits = r_.PartTypeTOC[k], self.PartSetData.ActorPartLists[k]
            count = 1
            if limits.bCanSelectMultipleParts:
                count = random.randint(limits.MultiplePartSelectionRange.Min, limits.MultiplePartSelectionRange.Max)
            some = random.sample(r_.AllParts[t_.StartIndex : t_.StartIndex + t_.NumParts], count)
            picked[k] = sorted(x.PartData.Name if x.PartData else "None" for x in some)
        return picked

    def layout(self):
        r_ = self.RuntimePartList
        return ([x.PartData and x.PartData.Name for x in r_.AllParts], [(x.StartIndex, x.NumParts) for x in r_.PartTypeTOC],
                [(x.MultiplePartSelectionRange.Min, x.MultiplePartSelectionRange.Max) for x in self.PartSetData.ActorPartLists],
                level(self))


u.find_object = find_object
claptrap = Machine([(60, 0, None), (20, 2, "Cash3"), (1, 2, box.Name)], "Table_SlotMachinePrizes_ClapTrap")


def spin(choice):
    ls.claptrap.value = choice
    claptrap.reels.clear()
    claptrap.Play_GetResults()
    assert len(claptrap.reels) == 1 and not errors, errors


real_name = claptrap.OnRep_Prize


def with_box():  # the fake machine only knows names, so hand over the real box
    if claptrap.Prize.PrizeItemPool_25_A315 and claptrap.Prize.PrizeItemPool_25_A315.Name == box.Name:
        claptrap.Prize.PrizeItemPool_25_A315 = box
    real_name()


claptrap.OnRep_Prize = with_box
ls.MOST_SECONDS, ls.MOST_DRAWS = 0.3, 5000
for _ in range(3):  # spinning again doesn't stack copies
    spin(ls.SEEIN_DEAD)
    assert claptrap.reels == [box.Name] and inside() == [ITEM]
assert contents(shared) == list(people), "the list other loot uses is untouched"
spin("Legendary class mod")
assert box.DefaultLoot[0].ItemAttachments[0].ItemPool is shared
spin(ls.SEEIN_DEAD)
spin(ls.NORMAL_LUCK)
assert box.DefaultLoot[0].ItemAttachments[0].ItemPool is shared, "also when it's back to luck"
spin(ls.SEEIN_DEAD)
ls.on_disable()
assert box.DefaultLoot[0].ItemAttachments[0].ItemPool is shared, "and when the mod is turned off"

# The best rolls: the same every time, and only from this machine
BEST = ["Stat_Primary_CritDamage", "Stat_Primary_WeaponDamage", "Stat_Secondary_FireRate",
        "Skill_Operative_Donnybrook_dlc1", "Skill_Operative_Donnybrook_dlc1", "Skill_Operative_PlayingDirty_dlc1",
        "Skill_Operative_PlayingDirty_dlc1", "Skill_Operative_ViolentViolence_dlc1"]
assert ITEM.layout() == normal
for _ in range(3):
    spin(ls.BEST_SEEIN_DEAD)
    assert inside() == [ITEM]
    for _ in range(20):
        assert ITEM.roll() == BEST
assert sorted(ITEM.layout()[0]) == sorted(normal[0]), "no part is lost"
for undo in (lambda: spin(ls.SEEIN_DEAD), lambda: spin(ls.NORMAL_LUCK), ls.on_disable,
             lambda: ls.on_map_loaded(None, None, None, None)):
    spin(ls.BEST_SEEIN_DEAD)
    assert ITEM.layout() != normal
    undo()
    assert ITEM.layout()[:2] == normal[:2], "random again"
assert ITEM.layout() == normal
assert len({tuple(ITEM.roll()) for _ in range(50)}) > 10
# A part that isn't in the game: nothing half changed, and still Seein' Dead
saved, ls.ROLLS[ls.BEST_SEEIN_DEAD] = ls.ROLLS[ls.BEST_SEEIN_DEAD], {4: ["ClassMod_Part_Stat_Secondary_FireRate"], 5: ["Gone"]}
spin(ls.BEST_SEEIN_DEAD)
assert ITEM.layout()[:2] == normal[:2] and inside() == [ITEM]
ls.ROLLS[ls.BEST_SEEIN_DEAD] = saved

# One item from every machine: each of the 45, always with its best rolls, and random again afterwards
assert sum(map(len, ls.ITEMS.values())) == 45 == len(ls.PARTS) and ls.item_type.value == ls.OFF
assert set(ls.PARTS) == {name for items in ls.ITEMS.values() for name in items} >= set(ls.ANOINTMENTS)
for kind, items in ls.ITEMS.items():
    assert ls.picked_items[kind].choices == list(items) and len(items) == 5
    ls.item_type.value = kind
    for name in items:
        ls.picked_items[kind].value = name
        for brand in ls.BRANDS if name == ls.COMPANY_MAN else ["Any brand"]:
            ls.company_man_brand.value = brand
            spin("Cash")  # whatever the machine itself is set to
            (got,) = inside()
            assert claptrap.reels == [box.Name] and (brand not in ls.BRANDS or got.path.endswith(f"_{brand}"))
            before = Gear(got.path).layout()
            assert level(got) == (0, "None") and level(Gear(got.path)) == (1, "Artifacts"), "at any level"
            for _ in range(10):
                picked = got.roll()
                assert picked == {k: sorted(v) for k, v in got.rolls.items()}, (name, picked)
            assert "{" not in got.path + "".join(sum(got.rolls.values(), []))
            # It lands in the tray: anointed, unless there's no such thing for it
            prize, other = Pickup(got), Pickup(ITEM)
            ls.on_prize_lands(None, NS(Pickup=other), None, None)
            for _ in range(2):  # and never twice
                ls.on_prize_lands(None, NS(Pickup=prize), None, None)
            can = [got.anointment] if got.RuntimeGenericPartList.PartList else []
            state = prize.CachedInventoryBalanceComponent
            assert [x.Name for x in state.GenericPartList] == can == [x.of for x in state.AbilityAspects[1:]], name
            assert state.UIStats == "card", "writing to the card crashes the game"
            assert not other.CachedInventoryBalanceComponent.GenericPartList
            ls.put_back()
            assert got.layout() == before, name
            late = Pickup(got)
            ls.on_prize_lands(None, NS(Pickup=late), None, None)
            assert not late.CachedInventoryBalanceComponent.GenericPartList, "only this machine's prize"
ls.company_man_brand.value = ls.ANY_BRAND
ls.picked_items["Artifact"].value = ls.COMPANY_MAN
seen = set()
for _ in range(60):
    spin("Cash")
    seen.add(inside()[0].path)
assert len(seen) == 9, "any brand"
ls.item_type.value = ls.OFF
spin("Cash")
assert claptrap.reels == ["Cash3"] and all(g.layout() == Gear(g.path).layout() for g in GEAR.values())
assert box.DefaultLoot[0].ItemAttachments[0].ItemPool is shared and not errors

installed[0] = False  # no DLC
spin(ls.SEEIN_DEAD)
assert inside() == list(people) and claptrap.reels == [box.Name], "still a legendary class mod"

# If something breaks, the machine still works normally
real, ls.read_prize = ls.read_prize, lambda _m: {}
machine.reels.clear()
machine.Play_GetResults()
assert len(machine.reels) == 1 and len(errors) == 1 and not ls.State.drawing
print("Lucky Slots: all checks passed")
