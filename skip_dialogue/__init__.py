"""Skip Dialogue for Borderlands 3 (runs on the bl-sdk Python SDK).

Press a key while someone is talking to jump to the next subtitle. A long line is shown as several
subtitles, so this moves the voice to where the next one starts. On the last one it moves to the end
of the line, and the game carries on with the next line by itself. The conversation is never
cancelled, so missions that wait for it still continue.
"""

from __future__ import annotations

import ctypes
import struct
from typing import Any

import unrealsdk
from mods_base import build_mod, get_pc, keybind
from unrealsdk import logging
from unrealsdk.hooks import Block
from unrealsdk.unreal import UObject, WeakPointer

from .engine_call import call

# Start a little early, so the first word of the next subtitle isn't cut off.
LEAD_SECONDS = 0.15
PAST_THE_END = 0.05
# The game changes subtitle when the time left runs out. Setting it to 0 itself would freeze it.
ALMOST_OVER = 0.01
# Sometimes a line's last word is split off as a subtitle of its own. That's not worth a stop.
TOO_SHORT = 0.5


DIALOGUE = "DialogControlSystem"
SUBTITLES = "GFxSubtitlesWidget"
found: dict[str, list[WeakPointer]] = {}


def log(message: str) -> None:
    logging.info(f"[Skip Dialogue] {message}")


def look_for(cls: str) -> None:
    """Remembers the game's objects of this class. Takes about 25 ms, so it isn't done every time."""
    live = [o for o in unrealsdk.find_all(cls, False) if "Default__" not in o._path_name()]
    found[cls] = [WeakPointer(o) for o in live]


def current(cls: str) -> list[UObject]:
    """Each map has its own, and the last map's can still be around, so there may be several."""
    return [o for o in (pointer() for pointer in found.get(cls, ())) if o is not None]


class Voice:
    """The line a character is saying."""

    def __init__(self, speaker: UObject) -> None:
        self.speaker = speaker
        self.statics = unrealsdk.find_class("WwiseGameplayStatics").ClassDefaultObject
        line = next(p for p in speaker.Class._properties() if p.Name == "CurrentPerformance")
        sound = next(p for p in line.Struct._properties() if p.Name == "PlayingAudioInstance")
        address = speaker._get_address() + line.Offset_Internal + sound.Offset_Internal
        self.handle = ctypes.string_at(address, sound.ElementSize)

    def ask(self, name: str, **arguments: bytes) -> bytes:
        result = call(self.statics, name, {"PlaybackInstance": self.handle, **arguments})
        return result.get("ReturnValue", b"")

    def is_playing(self) -> bool:
        return self.ask("IsAudioPlaying") != b"\x00"

    def length(self) -> float:
        return struct.unpack("<f", self.ask("GetEstimatedAudioDuration"))[0]

    def position(self) -> float | None:
        """Some voices, such as ones on the ECHO, don't say where they are."""
        seconds = struct.unpack("<f", self.ask("GetAudioPlaybackPosition"))[0]
        return seconds if seconds > 0 else None

    def move_to(self, seconds: float) -> None:
        self.ask("SetAudioPlaybackPosition", PlaybackPosition=struct.pack("<f", seconds))


def next_start(length: float, position: float, waiting: list[float]) -> float:
    """Where to move a voice to. `waiting` has the length of each subtitle after this one."""
    end = length + PAST_THE_END
    if sum(waiting) < TOO_SHORT:
        return end
    start = length - sum(waiting) - LEAD_SECONDS
    # Always go forwards, even if the voice is already ahead of its subtitles.
    return start if start > position else min(position + waiting[0], end)


def talking() -> tuple[list[Voice], list[str]]:
    """Everyone who's speaking, and why the others in the conversation don't count."""
    voices, others = [], []
    for thread in (t for system in current(DIALOGUE) for t in system.DialogThreads):
        speaker, line = thread.Speaker, thread.Performance
        # Lines waiting for their turn are in here too, and so are enemies' shouts.
        if speaker is None or line is None:
            others.append("empty")
        elif speaker.CurrentPerformance.Performance != line:
            others.append(f"{speaker.Name} is waiting")
        elif line.Style is not None and line.Style.bCallout:
            others.append(f"{speaker.Name} is shouting")
        elif not (voice := Voice(speaker)).is_playing():
            others.append(f"{speaker.Name} is silent")
        else:
            voices.append(voice)
    return voices, others


def subtitles() -> UObject | None:
    """The subtitle on screen, if there is one."""
    return next((w for w in current(SUBTITLES) if w.SubtitleLifetime > 0), None)


def skip() -> bool:
    """Jumps to the next subtitle. Returns whether there was anything to skip."""
    voices, _ = talking()
    if not voices or subtitles() is None:
        # What was found before may belong to the last map.
        look_for(DIALOGUE)
        look_for(SUBTITLES)
    voices, others = talking()
    widget = subtitles()
    shown = widget is not None
    if not voices:
        if shown:
            # They've finished speaking, but the subtitle is still up.
            widget.SubtitleLifetime = ALMOST_OVER
            log(f"cleared a subtitle nobody is saying: {len(current(DIALOGUE))} dialogues, {others}")
        return shown
    waiting = [line.Duration for line in widget.SubtitleLines] if shown else []
    left = widget.SubtitleLifetime + sum(waiting) if shown else 0.0

    def mismatch(voice: Voice) -> float:
        """If several people are talking, the subtitle is for the one with as much left to say."""
        at = voice.position()
        return 1.0 if at is None else abs(voice.length() - at - left)

    voice = min(voices, key=mismatch)
    length, position = voice.length(), voice.position()
    if position is None:
        position = max(length - left, 0.0) if shown else 0.0
    target = next_start(length, position, waiting)
    voice.move_to(target)
    if shown:
        widget.SubtitleLifetime = ALMOST_OVER
    log(f"{position:.1f} to {target:.1f} s of {length:.1f}, {len(waiting)} more subtitles in this line")
    return True


@keybind("Skip to the next subtitle", "Y")
def on_skip() -> type[Block] | None:
    if get_pc(possibly_loading=True) is None:
        return None
    try:
        # Only take the key away from the game when it did something.
        return Block if skip() else None
    except Exception as ex:  # noqa: BLE001
        logging.error(f"[Skip Dialogue] couldn't skip: {ex!r}")
        return None


build_mod()
