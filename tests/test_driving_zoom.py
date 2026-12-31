"""Runs driving_zoom against a fake game."""

import sys
import tempfile
import time
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
errors = []


class Obj:
    def __init__(self, path, cls="X", **fields):
        self._p, self.Class = path, NS(_inherits=lambda c, cls=cls: cls == c)
        self.__dict__.update(fields)

    def _path_name(self):
        return self._p


arm, capture = Obj("arm", TargetArmLength=5000.0), Obj("cap", FOVAngle=90.0)
settings = Obj("input", MiniMap_FoV=90.0, MiniMap_Distance=5000.0)
viewer = Obj("viewer", ZoneMapInputData=settings, MinimapSpringArm=arm, SceneCapture_MiniMap=capture, MiniMapScale=1.0)
foot = Obj("zane", GetAttachParentActor=lambda: None)
car = Obj("car", "OakVehicle", GetAttachParentActor=lambda: None)
passenger = Obj("zane", GetAttachParentActor=lambda: car)
pc = Obj("pc", Pawn=foot, SpawnedZoneMap=viewer)

u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: print("  ", m), error=lambda m: (errors.append(m), print("  ERR", m)))
u.find_class = lambda n: n
u.make_struct = lambda _n, **k: k["KeyName"]
h = types.ModuleType("unrealsdk.hooks")
h.Type, h.Block = NS(PRE=0, POST=1), "block"
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
tmp = tempfile.TemporaryDirectory()
b.SETTINGS_DIR = Path(tmp.name)
saves, held = [], set()
b.SliderOption = lambda n, v, *a, **k: NS(value=v, mod=NS(save_settings=lambda: saves.append(1)))
b.BoolOption = lambda n, v, **k: NS(value=v)
b.keybind = lambda *a, **k: (lambda f: f)
pc.IsInputKeyDown = held.__contains__
b.build_mod = lambda: None
b.get_pc = lambda **k: pc
b.hook = lambda *a, **k: (lambda f: f)
sys.modules.update({"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import driving_zoom as m  # noqa: E402


def frames(seconds):
    end, seen = time.monotonic() + seconds, []
    while time.monotonic() < end:
        m.on_draw_hud(None, None, None, None)
        seen.append(arm.TargetArmLength)
        time.sleep(0.01)
    return seen


frames(0.5)
assert arm.TargetArmLength == 5000, "nothing changes on foot"
pc.Pawn = car
seen = frames(1.3)
assert arm.TargetArmLength == settings.MiniMap_Distance == 10000, "zoomed out while driving"
assert any(5000 < x < 10000 for x in seen) and seen == sorted(seen), "smooth"
pc.Pawn = passenger
frames(0.4)
assert arm.TargetArmLength == 10000, "still zoomed out as a passenger"
(Path(tmp.name) / "driving_zoom_tuning.json").write_text('{"method": "fov"}')
m.State.report_at = 0
frames(0.8)
assert arm.TargetArmLength == 5000 and 126 < capture.FOVAngle < 127, "method can be switched live"
pc.Pawn = foot
frames(1.2)
assert abs(capture.FOVAngle - 90) < 0.001 and arm.TargetArmLength == 5000, "back to normal on foot"
pc.Pawn = car
frames(1.0)
m.on_map_loaded(None, None, None, None)
assert settings.MiniMap_FoV == 90 and capture.FOVAngle == 90, "reset on a new map"

# On foot, Left Alt and the wheel choose the zoom. The wheel alone still switches weapons.
pc.Pawn = foot
m.State.method = "distance"
(Path(tmp.name) / "driving_zoom_tuning.json").unlink()
frames(0.5)
m.SAVE_AFTER_SECONDS = 0.3
assert m.on_zoom_out() is None and m.foot_zoom.value == 1
held.add("LeftAlt")
assert [m.on_zoom_out() for _ in range(3)] == ["block"] * 3 and m.foot_zoom.value == 2
seen = frames(0.5)
assert arm.TargetArmLength == settings.MiniMap_Distance == 10000 and seen == sorted(seen)
assert len(saves) == 1, "saved once, after the last notch"
assert m.on_zoom_in() == "block" and m.foot_zoom.value == 1.5
for _ in range(20):
    assert m.on_zoom_out() == "block"
assert m.foot_zoom.value == 20
frames(0.5)
assert arm.TargetArmLength == 100000
for _ in range(20):
    m.on_zoom_in()
frames(0.5)
assert m.foot_zoom.value == 0.5 and arm.TargetArmLength == 2500, "closer than normal"
m.foot_zoom.value = 1.8  # from the slider in the menu
assert m.on_zoom_out() and m.foot_zoom.value == 2
# A vehicle keeps its own zoom, and the wheel does nothing there
pc.Pawn, m.zoom_level.value = car, 4.0
assert m.on_zoom_in() is None and m.foot_zoom.value == 2
frames(1.2)
assert arm.TargetArmLength == 20000
pc.Pawn = foot
frames(1.2)
assert arm.TargetArmLength == 10000, "back to the zoom you chose on foot"
m.on_map_loaded(None, None, None, None)
frames(1.0)
assert arm.TargetArmLength == 10000, "and on the next map"
held.clear()
m.scroll_alone.value = True
assert m.on_zoom_in() == "block" and m.foot_zoom.value == 1.5
frames(0.5)
m.on_disable()
assert arm.TargetArmLength == settings.MiniMap_Distance == 5000, "normal when turned off"
pc.SpawnedZoneMap = None
frames(0.4)
pc.Pawn = None
frames(0.4)
assert not errors, errors
print("driving zoom: ok")
