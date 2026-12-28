"""Lucky Slots for Borderlands 3 (runs on the bl-sdk Python SDK).

When you play a slot machine, it draws one prize from its table and then spins the reels to match.
This has it draw again, before the reels start, until it's the prize you chose for that machine in
the Mods menu. The machine still does everything else itself, so the reels, the price and the loot
are the game's own.
"""

from __future__ import annotations

import time
from typing import Any

from mods_base import SpinnerOption, build_mod, hook
from unrealsdk import logging
from unrealsdk.hooks import Block, Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

MACHINE = "/Game/InteractiveObjects/SlotMachine/_Shared/_Design/BPIO_SlotMachine.BPIO_SlotMachine_C"

NORMAL_LUCK = "Normal luck"
# What each choice is called in the game's prize tables.
PRIZES: dict[str, dict[str, str]] = {
    "ClapTrap": {
        "Legendary class mod": "ClassMod_Legendary",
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


def choose(name: str, table: str, about: str) -> SpinnerOption:
    choices = [*PRIZES[table], NORMAL_LUCK]
    return SpinnerOption(name, choices[0], choices, True, description=about)


claptrap = choose("Claptrap machine", "ClapTrap", "The prize every spin wins on the Claptrap machine.")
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


def read_prize(machine: UObject) -> dict[str, Any]:
    """The game adds a number and an ID to the name of each part of a prize."""
    prize = machine.Prize
    return {p.Name.split("_")[0]: getattr(prize, p.Name) for p in prize._type._properties()}


def wanted_prize(machine: UObject) -> str | None:
    """Part of the name of the prize to win. None leaves it to luck."""
    table = machine.SlotMachinePrizes.Name if machine.SlotMachinePrizes else ""
    for name, option in CHOICES.items():
        if name.lower() in table.lower() or name == "HiJinx" and "hijinx" in machine.Class.Name.lower():
            return PRIZES[name].get(option.value)
    return ANY_OTHER


def is_wanted(prize: dict[str, Any], wanted: str) -> bool:
    pool = prize["PrizeItemPool"]
    if int(prize["PrizeType"]) != LOOT or pool is None:
        return False
    # "Gun_Legendary" has to match a whole part of the name, such as "VaultLine_Gun_Legendary".
    return pool.Name.endswith(wanted)


def draw(machine: UObject, wanted: str) -> None:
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
    if State.reels_wanted:
        machine.OnRep_Prize()
    pool = prize["PrizeItemPool"]
    logging.info(f"[Lucky Slots] {pool.Name if pool else 'nothing'} after {draws} draws")


@hook(f"{MACHINE}:Play_GetResults", Type.PRE)
def on_draw(
    obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction
) -> type[Block] | None:
    if State.drawing:
        return None
    try:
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


build_mod()
