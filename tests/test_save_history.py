"""Runs save_history and the restore tool against a fake game and a temporary folder."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True


class Obj(NS):
    def _path_name(self):
        return self.path


class Option:
    def __init__(self, name, value, *_, **__):
        self.value = value


errors, shown = [], []
mission_class = NS(
    Name="Mission_Ep01_X_C",
    ClassDefaultObject=NS(FormattedMissionName=NS(FormatText="Children of the Vault: Part 1/2")),
)
pc = Obj(path="/Game/Maps/Zone_0/Prologue/Prologue_P.Prologue_P:PersistentLevel.PC", Pawn=1, PlayerState=NS(Level=7))
tracker = Obj(path="/Game/X.X:PersistentLevel.T", TrackedMission=mission_class)


def passthrough(*_a, **_k):
    return lambda f: f


unrealsdk = types.ModuleType("unrealsdk")
unrealsdk.logging = NS(info=lambda m: print("  ", m), error=lambda m: (errors.append(m), print("  ERR", m)))
unrealsdk.find_all = lambda *_a, **_k: [tracker]
hooks = types.ModuleType("unrealsdk.hooks")
hooks.Type = NS(PRE=0, POST=1)
unreal = types.ModuleType("unrealsdk.unreal")
unreal.BoundFunction = unreal.UObject = unreal.WrappedStruct = object
base = types.ModuleType("mods_base")
base.BoolOption = base.SliderOption = Option
base.build_mod = lambda: None
base.get_pc = lambda **_k: pc
base.hook = base.keybind = passthrough
ui = types.ModuleType("ui_utils")
ui.show_hud_message = lambda *a: shown.append(a)
sys.modules.update({"unrealsdk": unrealsdk, "unrealsdk.hooks": hooks, "unrealsdk.unreal": unreal, "mods_base": base, "ui_utils": ui})
sys.path.insert(0, str(ROOT))
import save_history as sh  # noqa: E402



def save(text, character=b"\x01A"):
    return b"GVAS header OakSaveGame\0" + b"\0\0\0\0" + character + text.encode()


tmp = Path(tempfile.mkdtemp(prefix="bl3test"))
sh.SAVE_ROOT = tmp / "Borderlands 3" / "Saved" / "SaveGames"
sh.HISTORY = tmp / "Borderlands 3 Save History"
sh.QUIET_SECONDS, sh.SAVE_TIMEOUT, sh.CHECK_SECONDS = 0.2, 1.0, 0.0
slot = sh.SAVE_ROOT / "123" / "1.sav"
slot.parent.mkdir(parents=True)
slot.write_bytes(save("start"))
(slot.parent / "profile.sav").write_bytes(b"GVAS profile")
content = [b""]
quick = slot.with_name("quick.sav")
pc.QuickSave = lambda: content[0] and quick.write_bytes(content[0])
other_slot = slot.with_name("2.sav")  # another character, played less recently
other_slot.write_bytes(save("other", b"\x01B"))
os.utime(other_slot, (1, 1))


def run_ticks(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        sh.on_draw_hud(None, None, None, None)
        time.sleep(0.02)


def zips():
    return sorted(sh.HISTORY.glob("*.zip"), key=lambda p: p.stat().st_mtime_ns)


try:
    sh.on_enable()
    assert len(zips()) == 1, "startup copy"

    sh.on_map_loaded(None, None, None, None)
    assert sh.State.mission.startswith("Children"), "mission found on map load"
    content[0] = save("timed save")
    sh.State.next_save = 0
    run_ticks(0.6)
    assert len(zips()) == 2 and "Lv7 - The Droughts - Children of the Vault" in zips()[1].name, zips()
    assert sh.State.next_save > time.monotonic() + 200, "next save is scheduled"
    with zipfile.ZipFile(zips()[1]) as z:
        assert z.read("123/1.sav") == save("timed save") and z.read("123/profile.sav") == b"GVAS profile"

    assert not quick.exists(), "quick.sav is tidied up"
    assert slot.read_bytes() == save("start"), "the character's own file is never touched"

    slot.write_bytes(save("timed save"))
    time.sleep(1)
    content[0] = b""  # the game ignores the request: nothing new, so no duplicate copy
    sh.save_now()
    run_ticks(1.3)
    assert len(zips()) == 2 and shown[-1][1] == "Already up to date", shown

    other = NS(Name="Mission_SkagDogDays_C", ClassDefaultObject=NS(FormattedMissionName=NS(FormatText="{title}")))
    content[0] = save("new mission")
    sh.on_mission_changed(None, NS(MissionClass=other), None, None)
    sh.State.next_save = 0
    run_ticks(0.6)
    assert len(zips()) == 3 and "Skag Dog Days" in zips()[2].name
    slot.write_bytes(save("new mission"))

    pc.Pawn = None  # loading screen or main menu: wait, don't save
    sh.State.next_save = 0
    run_ticks(0.1)
    assert len(zips()) == 3 and sh.State.copy_reason is None and sh.State.next_save
    assert not errors, errors
    print("save history: ok")

    # Restore the timed save, then undo that restore.
    shutil.copy(ROOT / "restore" / "Restore-BL3Save.ps1", sh.HISTORY)
    env = {**os.environ}
    output = []

    def restore(name):
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(sh.HISTORY / "Restore-BL3Save.ps1"),
             "-Pick", name, "-SaveRoot", str(sh.SAVE_ROOT), "-SkipGameCheck"],
            capture_output=True, text=True, env=env, timeout=40)
        print("  ", r.stdout.strip(), r.stderr.strip()[:400])
        output.append(r.stdout)
        return r.returncode

    assert restore(zips()[1].name) == 0 and slot.read_bytes() == save("timed save")
    assert (slot.parent / "profile.sav").read_bytes() == b"GVAS profile"
    safety = [p for p in zips() if "before restore" in p.name]
    assert len(safety) == 1
    time.sleep(1.1)
    assert restore(safety[0].name) == 0 and slot.read_bytes() == save("new mission"), "undo"

    bad = sh.HISTORY / "2020-01-01 bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("123/1.sav", "broken")
        z.writestr("_snapshot.txt", "file=123/1.sav\nsha256=00\ntime=x")
    time.sleep(1.1)
    assert restore(bad.name) == 1 and "Damaged copy" in output[-1] and slot.read_bytes() == save("new mission"), "damaged copy refused"
    # A copy from the first version, stored as quick.sav, goes back to the right character.
    old = sh.HISTORY / "2020-01-02 slot quick.zip"
    data = save("old style")
    with zipfile.ZipFile(old, "w") as z:
        z.writestr("123/quick.sav", data)
        z.writestr("_snapshot.txt", f"file=123/quick.sav\nsha256={hashlib.sha256(data).hexdigest()}\ntime=x")
    time.sleep(1.1)
    assert restore(old.name) == 0 and slot.read_bytes() == data, "old quick.sav copy"
    assert other_slot.read_bytes() == save("other", b"\x01B") and not quick.exists()
    assert not list(slot.parent.glob("*.restoring"))
    print("restore: ok")
finally:
    shutil.rmtree(tmp)
