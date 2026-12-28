"""Lucky Slots for Borderlands 3 (runs on the bl-sdk Python SDK).

When you play a slot machine, it draws one prize from its table and then spins the reels to match.
This has it draw again, before the reels start, until it's the prize you chose for that machine in
the Mods menu. The machine still does everything else itself, so the reels, the price and the loot
are the game's own.
"""

from __future__ import annotations

import time
from typing import Any

import unrealsdk
from mods_base import SpinnerOption, build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WeakPointer, WrappedStruct

MACHINE = "/Game/InteractiveObjects/SlotMachine/_Shared/_Design/BPIO_SlotMachine.BPIO_SlotMachine_C"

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


def choose(name: str, table: str, about: str) -> SpinnerOption:
    choices = [*PRIZES[table], NORMAL_LUCK]
    return SpinnerOption(name, choices[0], choices, True, description=about)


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


def read_prize(machine: UObject) -> dict[str, Any]:
    """The game adds a number and an ID to the name of each part of a prize."""
    prize = machine.Prize
    return {p.Name.split("_")[0]: getattr(prize, p.Name) for p in prize._type._properties()}


def wanted_prize(machine: UObject) -> tuple[str | None, str | None]:
    """Part of the name of the prize to win, and the choice if it's one exact item. None leaves it to
    luck."""
    table = machine.SlotMachinePrizes.Name if machine.SlotMachinePrizes else ""
    for name, option in CHOICES.items():
        if name.lower() in table.lower() or name == "HiJinx" and "hijinx" in machine.Class.Name.lower():
            return PRIZES[name].get(option.value), option.value if option.value in EXACT_ITEMS else None
    return ANY_OTHER, None


def swap(parts: Any, a: int, b: int) -> None:
    parts[a].PartData, parts[b].PartData = parts[b].PartData, parts[a].PartData


def pick_parts(item: UObject, rolls: dict[int, list[str]]) -> None:
    """Leaves the game only these parts to pick from. It ignores the odds when it picks several of a
    kind, so this moves them to the front of the list and shortens it."""
    kinds, parts = item.RuntimePartList.PartTypeTOC, item.RuntimePartList.AllParts
    places = {}
    for kind, names in rolls.items():
        start, count = kinds[kind].StartIndex, kinds[kind].NumParts
        order = [parts[i].PartData.Name for i in range(start, start + count)]
        for front, name in enumerate(names):
            if name not in order[front:]:
                logging.warning(f"[Lucky Slots] no {name} in your game, so this one is random")
                return
            found = order.index(name, front)
            order[front], order[found] = order[found], order[front]
            places.setdefault(kind, []).append((start + front, start + found))
    State.rolled, State.swaps, State.counts = WeakPointer(item), [], {}
    for kind, moves in places.items():
        for a, b in moves:
            swap(parts, a, b)
            State.swaps.append((a, b))
        State.counts[kind] = kinds[kind].NumParts
        kinds[kind].NumParts = len(moves)


def put_parts_back() -> None:
    item, swaps, counts = State.rolled(), State.swaps, State.counts
    State.rolled, State.swaps, State.counts = WeakPointer(), [], {}
    if item is None:
        return
    for a, b in reversed(swaps):
        swap(item.RuntimePartList.AllParts, a, b)
    for kind, count in counts.items():
        item.RuntimePartList.PartTypeTOC[kind].NumParts = count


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


def fill(box: UObject, choice: str) -> None:
    """Makes this item the only thing in the box. The list that was in it is used by other loot in the
    game, so this puts a changed copy in the box instead."""
    try:
        item = unrealsdk.find_object("InventoryBalanceData", EXACT_ITEMS[choice])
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
    if choice in ROLLS:
        pick_parts(item, ROLLS[choice])


def is_wanted(prize: dict[str, Any], wanted: str) -> bool:
    pool = prize["PrizeItemPool"]
    if int(prize["PrizeType"]) != LOOT or pool is None:
        return False
    # "Gun_Legendary" has to match a whole part of the name, such as "VaultLine_Gun_Legendary".
    return pool.Name.endswith(wanted)


def draw(machine: UObject, wanted: str, exact: str | None = None) -> None:
    started = time.perf_counter()
    draws = 0
    State.drawing, State.reels_wanted = True, False
    try:
        while True:
            machine.Play_GetResults()
            draws += 1
            prize = read_prize(machine)
            if is_wanted(prize, wanted):
                break
            if draws >= MOST_DRAWS or time.perf_counter() - started > MOST_SECONDS:
                # Such as a mission's own table. Any loot is better than nothing or a grenade.
                if int(prize["PrizeType"]) == LOOT or draws >= 2 * MOST_DRAWS:
                    break
    finally:
        State.drawing = False
    pool = prize["PrizeItemPool"]
    if exact is not None and is_wanted(prize, wanted):
        fill(pool, exact)
    if State.reels_wanted:
        machine.OnRep_Prize()
    logging.info(f"[Lucky Slots] {pool.Name if pool else 'nothing'} after {draws} draws")


@hook(f"{MACHINE}:Play_GetResults", Type.PRE)
def on_draw(
    obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    if State.drawing:
        return None
    try:
        put_back()
        wanted, exact = wanted_prize(obj)
        if wanted is None:
            return None
        draw(obj, wanted, exact)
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


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    # Loot from anywhere else is as random as always.
    put_back()


def on_disable() -> None:
    put_back()


build_mod()
