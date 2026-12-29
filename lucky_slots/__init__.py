"""Lucky Slots for Borderlands 3 (runs on the bl-sdk Python SDK).

When you play a slot machine, it draws one prize from its table and then spins the reels to match.
This has it draw again, before the reels start, until it's the prize you chose for that machine in
the Mods menu. You can also pick one weapon, grenade, shield or artifact, which every machine then
gives instead, with the best rolls it can have. The machine still does everything else itself, so the reels, the price and the loot
are the game's own.
"""

from __future__ import annotations

import random
import time
from typing import Any, NamedTuple

import unrealsdk
from mods_base import GroupedOption, SpinnerOption, build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

from .rolls import ANOINTMENTS, NOTHING, PARTS, SNTNL_CRYO

MACHINE = "/Game/InteractiveObjects/SlotMachine/_Shared/_Design/BPIO_SlotMachine.BPIO_SlotMachine_C"

PRIZE_LANDS = (
    "BndEvt__OakLootable_K2Node_ComponentBoundEvent_0_PickupAttachedDelegate__DelegateSignature_BPIO_SlotMachine"
)

NORMAL_LUCK = "Normal luck"
SEEIN_DEAD = "Seein' Dead (Zane)"
BEST_SEEIN_DEAD = "Best Seein' Dead (Zane)"
# What each choice is called in the game's prize tables.
PRIZES: dict[str, dict[str, str]] = {
    "ClapTrap": {
        "Legendary class mod": "ClassMod_Legendary",
        SEEIN_DEAD: "ClassMod_Legendary",
        BEST_SEEIN_DEAD: "ClassMod_Legendary",
        "Character skin": "PlayerSkin",
        "Character head": "PlayerHead",
        "Room decoration": "RoomDecoration",
        "Eridium": "Eridium3",
        "Cash": "Cash3",
    },
    "LootBoxer": {
        "Legendary gun": "GunLegendary",
        "E-tech gun": "GunETech",
        "Weapon skin": "WeaponSkin",
        "Weapon trinket": "WeaponTinket",
        "Eridium": "Eridium3",
        "Cash": "Cash3",
    },
    "VaultLine": {
        "Any legendary": "Legendary",
        "Legendary gun": "Gun_Legendary",
        "Legendary shield": "Shield_Legendary",
        "Legendary grenade mod": "GrenadeMod_Legendary",
        "Artifact": "Artifact",
        "Eridium": "Eridium3",
    },
    "HiJinx": {
        "Any legendary": "Legendary",
        "Legendary shield": "Shield_Legendary",
        "Legendary grenade mod": "GrenadeMod_Legendary",
        "Cash": "Cash3",
    },
}
ANY_OTHER = "Legendary"
# Choices that are one exact item. The machine's prize is a box of loot, so this is put in the box.
SEEIN_DEAD_ITEM = (
    "/Game/PatchDLC/Dandelion/Gear/CM/_D/PartSets/_U/OPE/"
    "InvBalD_CM_Operative_DLC1.InvBalD_CM_Operative_DLC1"
)
EXACT_ITEMS = {SEEIN_DEAD: SEEIN_DEAD_ITEM, BEST_SEEIN_DEAD: SEEIN_DEAD_ITEM}
# What to roll for each kind of part: two main stats, another stat, and five skill points.
STAT, SKILL = "ClassMod_Part_Stat_", "ClassMod_Part_Skill_Operative_"
ROLLS: dict[str, dict[int, list[str]]] = {
    BEST_SEEIN_DEAD: {
        3: [f"{STAT}Primary_WeaponDamage", f"{STAT}Primary_CritDamage"],
        4: [f"{STAT}Secondary_FireRate"],
        5: [f"{SKILL}PlayingDirty_dlc1"] * 2
        + [f"{SKILL}Donnybrook_dlc1"] * 2
        + [f"{SKILL}ViolentViolence_dlc1"],
    }
}
OUR_LIST = "LuckySlots_OneItem"

# The items you can pick, best first, and where the game keeps them. Some have another name there.
BASE, DLC = "/Game/Gear", "/Game/PatchDLC"
GUNS, SHARED = f"{BASE}/Weapons", "_Shared/_Design/_Unique"
MAYHEM = f"{DLC}/Mayhem2/Gear/Weapon/_Shared/_Unique"
GRENADES = f"{BASE}/GrenadeMods/_Design/_Unique"
COMPANY_MAN = "The Company Man"
ITEMS: dict[str, dict[str, str]] = {
    "Sniper rifle": {
        "Complex Root": f"{DLC}/Geranium/Gear/Weapon/_Unique/ImaginaryNumber/Balance/Balance_MAL_SR_ImaginaryNumber",
        "Skullmasher": f"{DLC}/Hibiscus/Gear/Weapon/_Unique/Skullmasher/Balance/Balance_SR_JAK_Skullmasher",
        "Sand Hawk": f"{MAYHEM}/SandHawk/Balance/Balance_SR_DAL_SandHawk",
        "Boogeyman": f"{DLC}/Ixora/Gear/Weapons/_Unique/Boogeyman/Balance/Balance_VLA_SR_Boogeyman",
        "Lyuda": f"{GUNS}/SniperRifles/Vladof/{SHARED}/Lyuda/Balance/Balance_VLA_SR_Lyuda",
    },
    "Pistol": {
        "Free Radical": f"{DLC}/Ixora2/Gear/Weapons/_Unique/Deatomizer/Balance/Balance_PS_MAL_Deatomizer",
        "Light Show": f"{DLC}/Geranium/Gear/Weapon/_Unique/Lasocannon/Balance/Balance_PS_VLA_Lasocannon",
        "Unkempt Harold": f"{DLC}/Geranium/Gear/Weapon/_Unique/UnkemptHarold/Balance/Balance_PS_TOR_UnkemptHarold",
        "Tizzy": f"{DLC}/Ixora/Gear/Weapons/_Unique/Tizzy/Balance/Balance_PS_COV_Tizzy",
        "Beacon": f"{DLC}/Geranium/Gear/Weapon/_Unique/Decoupler/Balance/Balance_PS_MAL_Decoupler",
    },
    "Shotgun": {
        "The Butcher": f"{GUNS}/Shotguns/Hyperion/{SHARED}/TheButcher/Balance/Balance_SG_HYP_TheButcher",
        "Hellwalker": f"{GUNS}/Shotguns/Jakobs/{SHARED}/_Legendary/Hellwalker/Balance/Balance_SG_JAK_Hellwalker",
        "Anarchy": f"{DLC}/Hibiscus/Gear/Weapon/_Unique/Anarchy/Balance/Balance_SG_TED_Anarchy",
        "Heart Breaker": f"{DLC}/Dandelion/Gear/Weapon/_Unique/HeartBreaker/Balance/Balance_SG_HYP_HeartBreaker",
        "Convergence": f"{DLC}/Alisma/Gear/Weapon/_Unique/Convergence/Balance/Balance_SG_HYP_Convergence",
    },
    "Assault rifle": {
        "Monarch": f"{MAYHEM}/Monarch/Balance/Balance_AR_VLA_Monarch",
        "Soulrender": f"{DLC}/Hibiscus/Gear/Weapon/_Unique/Soulrender/Balance/Balance_DAL_AR_Soulrender",
        "Blade Fury": f"{DLC}/VaultCard3/Gear/Weapons/Unique/BladeFury/Balance/Balance_AR_JAK_BladeFury",
        "O.P.Q. System": f"{DLC}/Event2/Gear/Weapon/_Unique/OPQ/Balance/Balance_ATL_AR_OPQ",
        "Rowan's Call": f"{GUNS}/AssaultRifles/Jakobs/{SHARED}/RowansCall/Balance/Balance_AR_JAK_RowansCall",
    },
    "SMG": {
        "Plasma Coil": f"{DLC}/Ixora/Gear/Weapons/_Unique/PlasmaCoil/Balance/Balance_SM_MAL_PlasmaCoil",
        "Flipper": f"{DLC}/Geranium/Gear/Weapon/_Unique/Flipper/Balance/Balance_SM_MAL_Flipper",
        "Needle Gun": f"{DLC}/Event2/Gear/Weapon/_Unique/NeedleGun/Balance/Balance_SM_TED_NeedleGun",
        "D.N.A.": f"{MAYHEM}/DNA/Balance/Balance_SM_MAL_DNA",
        "Blood-Starved Beast": f"{DLC}/Alisma/Gear/Weapon/_Unique/AshenBeast/Balance/Balance_SM_DAL_ETech_AshenBeast",
    },
    "Rocket launcher": {
        "Backburner": f"{MAYHEM}/Backburner/Balance/Balance_HW_VLA_ETech_BackBurner",
        "Kickcharger": f"{DLC}/Ixora/Gear/Weapons/_Unique/Kickcharger/Balance/Balance_HW_VLA_ETech_Kickcharger",
        "Plaguebearer": f"{MAYHEM}/Plague/Balance/Balance_HW_TOR_Plague",
        "Hive": f"{GUNS}/HeavyWeapons/Torgue/{SHARED}/Hive/Balance/Balance_HW_TOR_Hive",
        "Yellowcake": f"{DLC}/Event2/Gear/Weapon/_Unique/YellowCake/Balance/Balance_HW_COV_ETech_YellowCake",
    },
    "Grenade": {
        "It's Piss": f"{GRENADES}/Piss/Balance/InvBalD_GM_Piss",
        "Hex": f"{GRENADES}/Seeker/Balance/InvBalD_GM_Seeker",
        "Hunter-Seeker": f"{GRENADES}/HunterSeeker/Balance/InvBalD_GM_HunterSeeker",
        "Fish Slap": f"{DLC}/Event2/Gear/GrenadeMods/FishSlap/Balance/InvBalD_GM_FishSlap",
        "Ghast Call": f"{DLC}/BloodyHarvest/Gear/GrenadeMods/_Design/_Unique/FontOfDarkness/Balance/InvBalD_GM_TOR_FontOfDarkness",
    },
    "Shield": {
        "Re-Volter": f"{DLC}/Ixora2/Gear/Shields/_Unique/Re-Volter/Balance/InvBalD_Shield_Revolter",
        "Old God": f"{DLC}/Hibiscus/Gear/Shields/_Unique/OldGod/Balance/InvBalD_Shield_OldGod",
        "Infernal Wish": f"{DLC}/Ixora/Gear/Shields/_Unique/InfernalWish/Balance/InvBalD_Shield_InfernalWish",
        "Stop-Gap": f"{BASE}/Shields/_Design/_Uniques/StopGap/Balance/InvBalD_Shield_LGD_StopGap",
        "Super Soldier": f"{DLC}/VaultCard/Gear/Shields/Unique/SuperSoldier/Balance/InvBalD_Shield_SuperSoldier",
    },
    "Artifact": {
        COMPANY_MAN: f"{DLC}/Ixora2/Gear/Artifacts/_Unique/CompanyMan/{{0}}/Balance/InvBalD_Artifact_CompanyMan_{{0}}",
        "The Pearl of Ineffable Knowledge": f"{DLC}/Hibiscus/Gear/Artifacts/_Design/_Unique/PUK/Balance/InvBalD_Artifact_PUK",
        "Toboggan": f"{DLC}/Ixora/Gear/Artifacts/_Design/_Unique/Toboggan/Balance/InvBalD_Artifact_Toboggan",
        "Victory Rush": f"{DLC}/Raid1/Gear/Artifacts/VictoryRush/InvBalD_Artifact_VictoryRush",
        "Shlooter": f"{DLC}/VaultCard2/Gear/Artifacts/Unique/Shlooter/Balance/InvBalD_Artifact_Shlooter",
    },
}
BRANDS = ["Atlas", "CoV", "Dahl", "Hyperion", "Jakobs", "Maliwan", "Tediore", "Torgue", "Vladof"]
ANY_BRAND = "Any brand"
OFF = "Off"


def choose(name: str, table: str, about: str) -> SpinnerOption:
    choices = [*PRIZES[table], NORMAL_LUCK]
    return SpinnerOption(name, choices[0], choices, True, description=about)


item_type = SpinnerOption(
    "Item type",
    OFF,
    [OFF, *ITEMS],
    True,
    description="Pick a type and every slot machine gives the item chosen for that type below, on every"
    " spin, with the best rolls for Zane. Off gives each machine's own prize instead.",
)
picked_items = {
    kind: SpinnerOption(
        kind,
        next(iter(items)),
        list(items),
        True,
        description=f'The one to win when "Item type" is {kind}. Some need a DLC.',
    )
    for kind, items in ITEMS.items()
}
company_man_brand = SpinnerOption(
    "Company Man brand",
    ANY_BRAND,
    [ANY_BRAND, *BRANDS],
    True,
    description="The Company Man artifact boosts the guns of one brand. This is which one.",
)

claptrap = choose(
    "Claptrap machine",
    "ClapTrap",
    "The prize every spin wins on the Claptrap machine. A legendary class mod can be for any character."
    " Seein' Dead needs the Handsome Jackpot DLC. The best one has 2 Playin' Dirty, 2 Donnybrook,"
    " 1 Violent Violence, weapon damage, critical damage and fire rate.",
)
loot_boxer = choose(
    "Loot Boxer",
    "LootBoxer",
    "The prize every spin wins on Loot Boxer. E-tech guns are the red ones, in blue or purple rarity.",
)
vault_line = choose("Vault Line", "VaultLine", "The prize every spin wins on Vault Line.")
hi_jinx = choose("Hi Jinx", "HiJinx", "The prize every spin wins on Hi Jinx.")
CHOICES = {"ClapTrap": claptrap, "LootBoxer": loot_boxer, "VaultLine": vault_line, "HiJinx": hi_jinx}

LOOT = 2  # the other kinds of prize are nothing, and a live grenade
# A legendary takes about 150 draws, which is around 10 ms.
MOST_DRAWS = 5000
MOST_SECONDS = 0.3


class State:
    drawing: bool = False
    reels_wanted: bool = False
    filled: WeakPointer = WeakPointer()  # the box we put one item in
    lists_made: int = 0
    # The item whose parts we picked, and how to undo it: parts that swapped places, and how many of
    # each kind there were.
    rolled: WeakPointer = WeakPointer()
    swaps: list[tuple[int, int]] = []
    counts: dict[int, int] = {}
    ranges: dict[int, tuple[int, int]] = {}  # how many of a kind it can have
    minimums: list[tuple[float, str]] = []  # the levels it and its makers start at
    anointment: str | None = None


class Wanted(NamedTuple):
    prize: str  # part of its name in the machine's table
    item: str | None = None  # one exact item, by where the game keeps it
    parts: dict[int, list[str]] = {}
    anointment: str | None = None


def read_prize(machine: UObject) -> dict[str, Any]:
    """The game adds a number and an ID to the name of each part of a prize."""
    prize = machine.Prize
    return {p.Name.split("_")[0]: getattr(prize, p.Name) for p in prize._type._properties()}


def picked_item() -> Wanted | None:
    """The item picked for every machine, if there is one."""
    items = ITEMS.get(item_type.value)
    if items is None:
        return None
    name = picked_items[item_type.value].value
    path, parts = items[name], PARTS[name]
    if name == COMPANY_MAN:
        brand = company_man_brand.value
        brand = brand if brand in BRANDS else random.choice(BRANDS)
        path = path.format(brand)
        parts = {kind: [part.format(brand) for part in names] for kind, names in parts.items()}
    path = f"{path}.{path.rsplit('/', 1)[1]}"
    return Wanted(ANY_OTHER, path, parts, ANOINTMENTS.get(name, SNTNL_CRYO))


def wanted_prize(machine: UObject) -> Wanted | None:
    """None leaves it to luck."""
    if (picked := picked_item()) is not None:
        return picked
    table = machine.SlotMachinePrizes.Name if machine.SlotMachinePrizes else ""
    for name, option in CHOICES.items():
        if name.lower() in table.lower() or name == "HiJinx" and "hijinx" in machine.Class.Name.lower():
            prize, choice = PRIZES[name].get(option.value), option.value
            return prize and Wanted(prize, EXACT_ITEMS.get(choice), ROLLS.get(choice, {}))
    return Wanted(ANY_OTHER)


def part_name(entry: Any) -> str:
    return entry.PartData.Name if entry.PartData is not None else NOTHING


def swap(parts: Any, a: int, b: int) -> None:
    if a != b:
        parts[a].PartData, parts[b].PartData = parts[b].PartData, parts[a].PartData


def pick_parts(item: UObject, rolls: dict[int, list[str]]) -> None:
    """Leaves the game only these parts to pick from. It ignores the odds when it picks several of a
    kind, so this moves them to the front of the list and shortens it."""
    kinds, parts = item.RuntimePartList.PartTypeTOC, item.RuntimePartList.AllParts
    places = {}
    for kind, names in rolls.items():
        start, count = kinds[kind].StartIndex, kinds[kind].NumParts
        order = [part_name(parts[i]) for i in range(start, start + count)]
        for front, name in enumerate(names):
            if name not in order[front:]:
                logging.warning(f"[Lucky Slots] no {name} in your game, so this one is random")
                return
            found = order.index(name, front)
            order[front], order[found] = order[found], order[front]
            places.setdefault(kind, []).append((start + front, start + found))
    for kind, moves in places.items():
        for a, b in moves:
            swap(parts, a, b)
            State.swaps.append((a, b))
        State.counts[kind] = kinds[kind].NumParts
        kinds[kind].NumParts = len(moves)
        how_many = item.PartSetData.ActorPartLists[kind]
        if how_many.bCanSelectMultipleParts:  # all of them, not two or three
            limits = how_many.MultiplePartSelectionRange
            State.ranges[kind] = (limits.Min, limits.Max)
            limits.Min = limits.Max = len(moves)


def minimum_levels(item: UObject) -> list[Any]:
    found = []
    for maker in item.Manufacturers:
        found.append(maker.GameStageWeight.MinGameStage)
        if maker.ManufacturerData is not None:
            found.append(maker.ManufacturerData.MinGameStage)
    return found


def lift_minimum_level(item: UObject) -> None:
    """Some items can't drop below a level, such as artifacts before 27, and the prize would be nothing."""
    for least in minimum_levels(item):
        State.minimums.append((least.BaseValueConstant, least.DataTableValue.RowName))
        # Without a row it uses the number.
        least.BaseValueConstant, least.DataTableValue.RowName = 0, "None"


def put_parts_back() -> None:
    item, swaps, counts, ranges = State.rolled(), State.swaps, State.counts, State.ranges
    minimums = State.minimums
    State.rolled, State.swaps, State.counts, State.ranges = WeakPointer(), [], {}, {}
    State.minimums, State.anointment = [], None
    if item is None:
        return
    for least, (constant, row) in reversed(list(zip(minimum_levels(item), minimums, strict=False))):
        least.BaseValueConstant, least.DataTableValue.RowName = constant, row
    for a, b in reversed(swaps):
        swap(item.RuntimePartList.AllParts, a, b)
    for kind, count in counts.items():
        item.RuntimePartList.PartTypeTOC[kind].NumParts = count
    for kind, (least, most) in ranges.items():
        limits = item.PartSetData.ActorPartLists[kind].MultiplePartSelectionRange
        limits.Min, limits.Max = least, most


def anoint(pickup: UObject) -> None:
    """Prizes never have an anointment of their own, so this adds it, and what it does, to the item.

    The item's card is left alone: it only shows the anointment from the next time the game is started,
    when it makes the item again. Writing to the card (UIStats) from here crashes the game, because it
    has lists inside lists."""
    state, item = pickup.CachedInventoryBalanceComponent, State.rolled()
    if State.anointment is None or state is None or item is None or state.InventoryBalanceData != item:
        return
    parts = (entry.PartData for entry in item.RuntimeGenericPartList.PartList)
    part = next((p for p in parts if p is not None and p.Name == State.anointment), None)
    if part is None or len(state.GenericPartList) > 0:  # artifacts don't have any
        return
    for aspect in part.AspectList:
        if aspect is not None and aspect.Class.Name == "InventoryAbilityAspectData":
            state.AbilityAspects.append(aspect)
    state.GenericPartList.append(part)
    logging.info(f"[Lucky Slots] {item.Name} with {part.Name}")


def put_back() -> None:
    """Gives the box its own list back. Ours has kept hold of it."""
    put_parts_back()
    box = State.filled()
    State.filled = WeakPointer()
    if box is None:
        return
    for setup in box.DefaultLoot:
        for part in setup.ItemAttachments:
            if part.ItemPool is not None and part.ItemPool.Name.startswith(OUR_LIST):
                part.ItemPool = part.ItemPool.BalancedItems[1].ItemPoolData


def fill(box: UObject, wanted: Wanted) -> None:
    """Makes this item the only thing in the box. The list that was in it is used by other loot in the
    game, so this puts a changed copy in the box instead."""
    try:
        item = unrealsdk.find_object("InventoryBalanceData", wanted.item)
    except ValueError:
        logging.warning("[Lucky Slots] that item isn't in your game, so this is a normal prize")
        return
    for setup in box.DefaultLoot:
        for part in setup.ItemAttachments:
            own = part.ItemPool
            if own is None or len(own.BalancedItems) < 2:
                continue
            State.lists_made += 1  # two with the same name would overwrite each other
            name = f"{OUR_LIST}_{State.lists_made}"
            ours = unrealsdk.construct_object("ItemPoolData", box, name, template_obj=own)
            for entry in ours.BalancedItems:
                entry.Weight.BaseValueConstant = entry.Weight.BaseValueScale = 0
            first, second = ours.BalancedItems[0], ours.BalancedItems[1]
            # The first is only a link to the item. The game drops the second, or nothing without it.
            first.InventoryBalanceData = first.ResolvedInventoryBalanceData = item
            first.ItemPoolData = None
            first.Weight.BaseValueConstant = first.Weight.BaseValueScale = 1
            second.ItemPoolData = own  # never picked, but the game won't unload it
            part.ItemPool = ours
            State.filled = WeakPointer(box)
    State.rolled, State.anointment = WeakPointer(item), wanted.anointment
    lift_minimum_level(item)
    pick_parts(item, wanted.parts)


def is_wanted(prize: dict[str, Any], wanted: str) -> bool:
    pool = prize["PrizeItemPool"]
    if int(prize["PrizeType"]) != LOOT or pool is None:
        return False
    # "Gun_Legendary" has to match a whole part of the name, such as "VaultLine_Gun_Legendary".
    return pool.Name.endswith(wanted)


def draw(machine: UObject, wanted: Wanted) -> None:
    started = time.perf_counter()
    draws = 0
    level = machine.BalanceState.GameStage
    State.drawing, State.reels_wanted = True, False
    try:
        while True:
            # A prize with a minimum level, such as an artifact, raises the machine to it for good.
            machine.BalanceState.GameStage = level
            machine.Play_GetResults()
            draws += 1
            prize = read_prize(machine)
            if is_wanted(prize, wanted.prize):
                break
            if draws >= MOST_DRAWS or time.perf_counter() - started > MOST_SECONDS:
                # Such as a mission's own table. Any loot is better than nothing or a grenade.
                if int(prize["PrizeType"]) == LOOT or draws >= 2 * MOST_DRAWS:
                    break
    finally:
        State.drawing = False
    pool = prize["PrizeItemPool"]
    if wanted.item is not None and is_wanted(prize, wanted.prize):
        fill(pool, wanted)
        machine.BalanceState.GameStage = level  # the box's own minimum doesn't matter either
    if State.reels_wanted:
        machine.OnRep_Prize()
    what = wanted.item.rsplit(".", 1)[1] if wanted.item is not None else "its own loot"
    logging.info(
        f"[Lucky Slots] {pool.Name if pool else 'nothing'} after {draws} draws, for {what},"
        f" level {machine.BalanceState.GameStage}"
    )


@hook(f"{MACHINE}:Play_GetResults", Type.PRE)
def on_draw(
    obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    if State.drawing:
        return None
    try:
        put_back()
        wanted = wanted_prize(obj)
        if wanted is None:
            return None
        draw(obj, wanted)
    except Exception as ex:  # noqa: BLE001
        # Let the machine draw a normal prize.
        logging.error(f"[Lucky Slots] couldn't pick a prize: {ex!r}")
        return None
    return Block


@hook(f"{MACHINE}:OnRep_Prize", Type.PRE)
def on_reels_start(
    _obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    """Drawing a prize also starts the reels, so hold them until the last draw."""
    if not State.drawing:
        return None
    State.reels_wanted = True
    return Block


@hook(f"{MACHINE}:{PRIZE_LANDS}", Type.PRE)
def on_prize_lands(_obj: UObject, args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    try:
        if args.Pickup is not None:
            anoint(args.Pickup)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Lucky Slots] couldn't add the anointment: {ex!r}")


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    # Loot from anywhere else is as random as always.
    put_back()


def on_disable() -> None:
    put_back()


# The machines' own switchers aren't in a group, so that the choices saved before there was one still load.
build_mod(
    options=[
        *CHOICES.values(),
        GroupedOption("One item from every machine", [item_type, *picked_items.values(), company_man_brand]),
    ]
)
