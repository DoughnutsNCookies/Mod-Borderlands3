"""Runs dps_tracker against a fake fight."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parents[1]))
errors, drawn, clock = [], [], [100.0]


class Weak:
    def __init__(self, obj=None):
        self.obj = obj

    def __call__(self):
        return self.obj


class Thing:
    """Compared by identity, like the game's objects."""

    def __init__(self, **fields):
        self.__dict__.update(fields)


zane = Thing(Instigator=None)
pc = Thing(Pawn=zane, PrimaryCharacter=zane, Instigator=None, SpawnedZoneMap=Thing(bEchoMenuOpen=False))
fonts = [Thing(Name="Roboto"), Thing(Name="PosteramaText-Regular_Font")]
u = types.ModuleType("unrealsdk")
u.logging = NS(error=errors.append)
u.make_struct = lambda _name, **kw: NS(**kw)
u.find_all = lambda *_a: fonts
u.find_class = lambda _n: NS(ClassDefaultObject=NS(GetTimeSeconds=lambda _pc: clock[0]))
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
r.WeakPointer = Weak
b = types.ModuleType("mods_base")
b.hook = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.get_pc = lambda possibly_loading=False: pc
b.SliderOption = lambda _name, value, *_a, **_k: NS(value=value)
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
dps = importlib.import_module("dps_tracker")
Meter = dps.Meter

# ---- The number
m = Meter()
assert m.read(1.0, 5) == (0.0, False)
m.hit(10.0, 300.0, 5)
assert m.read(10.0, 5) == (300.0, True), "one hit counts as a second, not as infinite damage"
for i in range(1, 100):  # 100 damage, 10 times a second
    m.hit(10.0 + i / 10, 100.0, 5)
rate, fighting = m.read(19.9, 5)
assert fighting and abs(rate - 1000) < 25, rate
assert m.read(22.4, 5)[0] < 600, "falls when you stop"
rate, fighting = m.read(30.0, 5)
assert not fighting and abs(rate - (300 + 9900) / 9.9) < 0.1, "then the whole fight's average"
m.hit(40.0, 50.0, 5)
assert m.read(40.5, 5) == (50.0, True), "a new fight starts from nothing"
m.hit(3.0, 80.0, 5)
assert m.read(3.0, 5) == (80.0, True), "a new map restarts the clock"
assert m.read(1.0, 5) == (0.0, False)


# ---- Whose damage counts
def hit(damage, attacker, target=None):
    dps.on_damage(Thing(GetOwner=lambda: target), NS(Damage=damage, InstigatedBy=attacker), None, None)


enemy = Thing(Instigator=None)
hit(100.0, pc, enemy)
hit(50.0, Thing(Instigator=zane), enemy)  # his clone
hit(999.0, Thing(Instigator=enemy), zane)  # an enemy
hit(999.0, None, enemy)
hit(999.0, pc, zane)  # himself
hit(0.0, pc, enemy)
assert dps.State.meter.total == 150.0 and not errors


# ---- On screen
class Hud:
    bShowHUD, Canvas = True, NS(SizeX=3840, SizeY=2160)

    def GetTextSize(self, text, _w, _h, _font, scale):
        return ..., len(text) * 12 * scale, 30.0 * scale

    def DrawText(self, text, colour, x, y, font, scale, _scaled):
        drawn.append((text, colour, x, y, font.Name, scale))


hud = Hud()


def frame():
    drawn.clear()
    clock[0] += 0.3
    dps.on_draw_hud(hud, None, None, None)
    return drawn[-1] if drawn else None


text, colour, x, y, name, scale = frame()
assert text == "DPS 150" and colour.R == 1 and colour.A == 1 and name == "PosteramaText-Regular_Font"
assert len(drawn) == 5 and all(c.R == 0 for _, c, *_ in drawn[:4]), "white on a dark outline"
wide = len(text) * 12 * scale
assert abs(x + wide / 2 - 1920) < 1, "centred"
assert 0.84 * 2160 < y and y + 30 * scale < 0.878 * 2160, "between the subtitles and the XP pop-ups"
hud.Canvas = NS(SizeX=1920, SizeY=1080)
assert abs(frame()[5] - scale / 2) < 0.001, "the same size on a smaller screen"
clock[0] += 20
assert frame()[1].A < 1, "dims after the fight"
hit(1234567.0, pc, enemy)
assert frame()[0] == "DPS 1,234,567"
pc.SpawnedZoneMap.bEchoMenuOpen = True
assert frame() is None, "not over the menus"
pc.SpawnedZoneMap.bEchoMenuOpen = False
hud.bShowHUD = False
assert frame() is None
pc.Pawn, hud.bShowHUD = None, True
assert frame() is None and not errors

# Something breaks: it says so once
pc.Pawn, hud.Canvas = zane, NS()
frame(), frame()
assert len(errors) == 1
print("DPS Tracker: all checks passed")
