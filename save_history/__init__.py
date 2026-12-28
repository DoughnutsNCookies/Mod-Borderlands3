"""Save History for Borderlands 3 (runs on the bl-sdk Python SDK).

Every few minutes, and whenever the tracked mission changes, asks the game to save and keeps a
copy. Copies are never deleted. "Restore Borderlands 3 Save.cmd" in the history folder puts one
back.

The game's QuickSave writes a full save of the current character, but into "quick.sav" instead of
the character's own file. Each copy is therefore stored under the character's file name, and
quick.sav is removed again so it can't be mistaken for a second character.
"""

from __future__ import annotations

import hashlib
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import unrealsdk
from mods_base import BoolOption, SliderOption, build_mod, get_pc, hook, keybind
from ui_utils import show_hud_message
from unrealsdk import logging
from unrealsdk.hooks import Type
from unrealsdk.unreal import BoundFunction, UObject, WrappedStruct

from .map_names import MAP_NAMES

MY_GAMES = Path.home() / "Documents" / "My Games"
SAVE_ROOT = MY_GAMES / "Borderlands 3" / "Saved" / "SaveGames"
HISTORY = MY_GAMES / "Borderlands 3 Save History"

CHECK_SECONDS = 1.0  # how often to look at the clock and the files
QUIET_SECONDS = 2.0  # the save file must be untouched for this long before it's copied
SAVE_TIMEOUT = 15.0  # stop waiting for the game to write, and copy what is there
MAP_LOAD_DELAY = 20.0  # let a map settle before the first save in it
MISSION_DELAY = 5.0  # let rewards arrive before saving a mission change
RETRY_SECONDS = 20.0  # try again this much later if the game can't save now


class State:
    next_check: float = 0.0
    next_save: float | None = None
    next_reason: str = ""
    # Set while waiting for the game to finish writing.
    copy_reason: str | None = None
    copy_deadline: float = 0.0
    requested_at: float = 0.0
    message: bool = False
    # What the copies are labelled with.
    mission: str = ""
    last_hash: dict[str, str] = {}


def log(message: str) -> None:
    logging.info(f"[Save History] {message}")


def character_saves() -> list[Path]:
    """Every character's own save file (1.sav, 2.sav, ...), most recently written first."""
    saves = [p for p in SAVE_ROOT.glob("*/*.sav") if re.fullmatch(r"[0-9a-fA-F]+", p.stem)]
    return sorted(saves, key=lambda p: p.stat().st_mtime, reverse=True)


def character_key(data: bytes) -> bytes:
    """The start of the save's contents, which holds the character's ID.

    It's scrambled, but the same way in every save, so equal bytes mean the same character.
    """
    marker = b"OakSaveGame\0"
    start = data.index(marker) + len(marker) + 4
    return data[start : start + 2]


def owner_of(quick: Path) -> Path | None:
    """The character file that a quick save belongs to."""
    key = character_key(quick.read_bytes())
    for save in character_saves():
        if save.parent == quick.parent and character_key(save.read_bytes()) == key:
            return save
    return None


def mission_name(mission_class: UObject | None) -> str:
    if mission_class is None:
        return ""
    try:
        name = str(mission_class.ClassDefaultObject.FormattedMissionName.FormatText).strip()
    except Exception:  # noqa: BLE001
        name = ""
    if name and "{" not in name:
        return name
    # Most titles are templates the SDK can't fill in, so tidy up the internal name instead:
    # Mission_Ep01_ChildrenOfTheVault_C -> Ep01 Children Of The Vault
    name = re.sub(r"^Mission_|_C$", "", str(mission_class.Name)).replace("_", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def find_mission() -> None:
    """Look up the tracked mission. Slow, so only done once per map load."""
    try:
        for tracker in unrealsdk.find_all("MissionTrackerBase", exact=False):
            if "PersistentLevel" in tracker._path_name() and tracker.TrackedMission is not None:
                State.mission = mission_name(tracker.TrackedMission)
                return
    except Exception as ex:  # noqa: BLE001
        log(f"couldn't read the tracked mission: {ex!r}")


def map_name(pc: UObject) -> str:
    internal = pc._path_name().split(".")[0].rsplit("/", 1)[-1]
    return MAP_NAMES.get(internal.lower(), internal)


def playing_pc() -> UObject | None:
    """The player controller, but only while a character is in a map."""
    pc = get_pc(possibly_loading=True)
    if pc is None or pc.Pawn is None or "MenuMap" in pc._path_name():
        return None
    return pc


def write_copy(
    save: Path,
    data: bytes,
    reason: str,
    level: str,
    place: str,
    mission: str,
) -> Path | None:
    """Zip the data as this character's save. Returns None if it was already copied."""
    digest = hashlib.sha256(data).hexdigest()
    if State.last_hash.get(save.name) == digest:
        return None
    profile = save.with_name("profile.sav")

    parts = [time.strftime("%Y-%m-%d_%H-%M-%S"), f"slot {save.stem}"]
    parts += [part for part in (level and f"Lv{level}", place, mission) if part]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", " - ".join(parts))[:150].rstrip(" .")

    HISTORY.mkdir(parents=True, exist_ok=True)
    target = HISTORY / f"{name}.zip"
    temp = HISTORY / f"{name}.tmp"
    note = "\n".join(
        (
            f"reason={reason}",
            f"time={time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"level={level}",
            f"map={place}",
            f"mission={mission}",
            f"file={save.parent.name}/{save.name}",
            f"sha256={digest}",
        ),
    )
    with zipfile.ZipFile(temp, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr(f"{save.parent.name}/{save.name}", data)
        if profile.exists():
            archive.writestr(f"{save.parent.name}/profile.sav", profile.read_bytes())
        archive.writestr("_snapshot.txt", note)
    temp.replace(target)
    State.last_hash[save.name] = digest
    return target


def schedule(delay: float, reason: str) -> None:
    State.next_save = time.monotonic() + delay
    State.next_reason = reason


def schedule_interval() -> None:
    schedule(minutes.value * 60, "every few minutes")


def start_save(reason: str, message: bool = False) -> None:
    """Ask the game to save. The copy is made once the file has been written."""
    pc = playing_pc()
    if pc is None:
        schedule(RETRY_SECONDS, reason)
        return
    State.requested_at = time.time()
    State.copy_deadline = time.monotonic() + SAVE_TIMEOUT
    State.copy_reason = reason
    State.message = message
    pc.QuickSave()


def fresh_quick_save() -> Path | None:
    """The quick save written since the last request, if there is one."""
    for quick in SAVE_ROOT.glob("*/quick.sav"):
        if quick.stat().st_mtime >= State.requested_at - 1:
            return quick
    return None


def finish_save() -> None:
    quick = fresh_quick_save()
    timed_out = time.monotonic() >= State.copy_deadline
    settled = quick is not None and time.time() - quick.stat().st_mtime >= QUIET_SECONDS
    if not settled and not timed_out:
        return

    reason, message = State.copy_reason or "", State.message
    State.copy_reason = None
    schedule_interval()

    owner = owner_of(quick) if quick is not None and settled else None
    if owner is not None:
        source = quick
    else:
        log("no usable quick save, copying the game's own last save instead")
        source = owner = next(iter(character_saves()), None)
    if source is None or owner is None:
        log(f"no save files found in {SAVE_ROOT}")
        return

    pc = playing_pc()
    level = str(pc.PlayerState.Level) if pc is not None else ""
    place = map_name(pc) if pc is not None else ""
    copied = write_copy(owner, source.read_bytes(), reason, level, place, State.mission)
    if source is quick:
        source.unlink()
    log(f"{reason}: {copied.name if copied else 'nothing new since the last copy'}")
    if message or show_messages.value:
        show_hud_message("Save History", "Progress saved" if copied else "Already up to date")


@hook("/Script/Engine.HUD:ReceiveDrawHUD", Type.POST)
def on_draw_hud(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    now = time.monotonic()
    if now < State.next_check:
        return
    State.next_check = now + CHECK_SECONDS
    try:
        if State.copy_reason is not None:
            finish_save()
        elif State.next_save is not None and now >= State.next_save:
            State.next_save = None
            start_save(State.next_reason)
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Save History] failed: {ex!r}")
        State.copy_reason = None
        schedule(RETRY_SECONDS, "retry")


@hook("/Script/Engine.PlayerController:ServerNotifyLoadedWorld", Type.POST)
def on_map_loaded(_obj: UObject, _args: WrappedStruct, _ret: Any, _func: BoundFunction) -> None:
    State.copy_reason = None
    find_mission()
    schedule(MAP_LOAD_DELAY, "entered a map")


@hook("/Script/GbxMission.PlayerMissionComponent:ClientTrackedMissionChanged", Type.POST)
def on_mission_changed(
    _obj: UObject,
    args: WrappedStruct,
    _ret: Any,
    _func: BoundFunction,
) -> None:
    name = mission_name(args.MissionClass)
    if not name or name == State.mission:
        return
    State.mission = name
    log(f"mission is now {name!r}")
    if on_new_mission.value and State.copy_reason is None:
        schedule(MISSION_DELAY, "mission changed")


@keybind("Save a copy now", "F6")
def save_now() -> None:
    if playing_pc() is not None and State.copy_reason is None:
        start_save("saved by hand", message=True)


def on_minutes_changed(_option: SliderOption, value: float) -> None:
    State.next_save = time.monotonic() + value * 60
    State.next_reason = "every few minutes"


minutes = SliderOption(
    "Minutes between saves",
    5,
    1,
    30,
    description="How often to save and keep a copy.",
    on_change_while_enabled=on_minutes_changed,
)
on_new_mission = BoolOption(
    "Save when the mission changes",
    True,
    description="Also keep a copy whenever you start tracking a different mission.",
)
show_messages = BoolOption(
    "Show a message each time",
    False,
    description="Show a message for automatic saves too. F6 always shows one.",
)


def on_enable() -> None:
    # Keep whatever is on disk before anything new is written.
    try:
        save = next(iter(character_saves()), None)
        if save is not None:
            copied = write_copy(save, save.read_bytes(), "game started", "", "", "")
            log(f"game started: {copied.name if copied else 'nothing new'}")
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Save History] couldn't copy the save at startup: {ex!r}")
    schedule_interval()


def on_disable() -> None:
    State.next_save = None
    State.copy_reason = None


build_mod()
