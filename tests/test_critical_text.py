"""Runs critical_text against a fake game."""

import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

sys.dont_write_bytecode = True
errors = []


def vector(v):
    return NS(X=v, Y=v, Z=v)


def by_hit_size():
    scale = NS(ParameterName="NumberSize", MinOutput=vector(1.0), MaxOutput=vector(2.5))
    return NS(Class=NS(Name="ParticleModuleSizeScale"), SizeScale=NS(Distribution=scale))


def emitter(material, by_hit):
    pop = NS(Class=NS(Name="ParticleModuleSizeScale"), SizeScale=NS(Distribution=NS(ConstantCurve=())))
    modules = [NS(Class=NS(Name="ParticleModuleSize")), pop, by_hit]
    level = NS(RequiredModule=NS(Material=material and NS(Name=material)), Modules=modules)
    return NS(LODLevels=[level]), by_hit.SizeScale.Distribution


def new_effect():
    words = by_hit_size()  # the game has one for all the words
    made = {name: emitter(name, words) for name in ("M_FX_Critical", "M_FX_Resist", "M_FX_Immune")}
    made |= {name: emitter(name, by_hit_size()) for name in ("M_Display_Damage_Numbers", None)}
    return NS(Emitters=[e for e, _ in made.values()]), {name: s for name, (_, s) in made.items()}


game = {"effect": None}


def find_object(cls, path):
    if game["effect"] is None:
        raise ValueError(path)
    return game["effect"]


u = types.ModuleType("unrealsdk")
u.logging = NS(info=lambda m: print("  ", m), error=lambda m: (errors.append(m), print("  ERR", m)))
u.find_object = find_object
h = types.ModuleType("unrealsdk.hooks")
h.Type = NS(PRE=0, POST=1)
r = types.ModuleType("unrealsdk.unreal")
r.BoundFunction = r.UObject = r.WrappedStruct = object
b = types.ModuleType("mods_base")
b.SliderOption = lambda n, v, *a, **k: NS(value=v)
b.build_mod = lambda: None
b.hook = lambda *a, **k: (lambda f: f)
sys.modules.update({"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import critical_text as m  # noqa: E402


def check():
    m.State.next_check = 0
    m.on_draw_hud(None, None, None, None)


def sizes(s):
    return s.MinOutput.X, s.MinOutput.Y, s.MinOutput.Z, s.MaxOutput.X, s.MaxOutput.Y, s.MaxOutput.Z


NORMAL = (1, 1, 1, 2.5, 2.5, 2.5)
check()  # before the effect is loaded

game["effect"], scales = new_effect()
check()
check()
assert sizes(scales["M_FX_Critical"]) == (0.5, 0.5, 0.5, 1.25, 1.25, 1.25), "half, and only once"
others = [scales["M_Display_Damage_Numbers"], scales[None]]
assert all(sizes(s) == NORMAL for s in others), "the numbers stay the same"

m.size.value = 0
check()
assert sizes(scales["M_FX_Critical"]) == (0,) * 6, "0 hides it"

m.size.value = 80
game["effect"], scales = new_effect()  # loaded again with a new map
check()
assert sizes(scales["M_FX_Critical"]) == (0.8, 0.8, 0.8, 2, 2, 2)

m.on_disable()
assert sizes(scales["M_FX_Critical"]) == NORMAL, "turning it off puts the game's size back"
assert not errors, errors
print("OK")
