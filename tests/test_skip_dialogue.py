"""Runs skip_dialogue against a fake conversation, with timings recorded from the real game."""

import importlib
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
u.logging = NS(info=logs.append, error=errors.append)
h = types.ModuleType("unrealsdk.hooks")
h.Block = Block
r = types.ModuleType("unrealsdk.unreal")
r.UObject, r.WeakPointer = object, Weak
b = types.ModuleType("mods_base")
b.keybind = lambda *_a: lambda f: f
b.build_mod = lambda: None
b.get_pc = lambda possibly_loading=False: NS()
sys.modules |= {"unrealsdk": u, "unrealsdk.hooks": h, "unrealsdk.unreal": r, "mods_base": b}
sd = importlib.import_module("skip_dialogue")

# Where to jump to: Lilith's 9.26 s line, shown as 7.21 s and then 2.05 s
assert abs(sd.next_start(9.26, 1.0, [2.05]) - (7.21 - sd.LEAD_SECONDS)) < 0.001
assert sd.next_start(9.26, 8.0, []) > 9.26, "the last subtitle goes to the end of the line"
assert sd.next_start(13.6, 9.9, [0.2]) > 13.6, "a last word on its own isn't worth a stop"
assert sd.next_start(12.0, 1.0, [4.0, 3.0]) < 5.0, "only as far as the next one, not the last"
assert 7.1 < sd.next_start(9.26, 7.1, [2.05]) <= 9.31, "never backwards"


class FakeVoice:
    def __init__(self, speaker):
        self.s = speaker

    is_playing = lambda self: self.s.playing
    length = lambda self: self.s.length
    position = lambda self: self.s.at if self.s.tells else None

    def move_to(self, seconds):
        self.s.at = seconds
        self.s.playing = seconds < self.s.length


sd.Voice = FakeVoice


def person(length, at=0.0, playing=True, callout=False, speaking=True, tells=True):
    line = NS(Style=NS(bCallout=callout))
    who = NS(Name="someone", tells=tells, length=length, at=at, playing=playing, CurrentPerformance=NS(Performance=line if speaking else None))
    return who, NS(Speaker=who, Performance=line)


world = {}
searches = []


def find_all(cls, _exact):
    searches.append(cls)
    return world.get(cls, [])


u.find_all = find_all


def named(path, **fields):
    return NS(_path_name=lambda: path, Name=path, **fields)


def scene(*threads, shown=0.0, waiting=(), old=()):
    """A new map, with whatever is left of `old` ones."""
    widget = named("Subs", SubtitleLifetime=shown, SubtitleLines=[NS(Duration=d) for d in waiting])
    system = named("Dialogue", DialogThreads=[t for _, t in threads])
    default = named("Default__Dialogue", DialogThreads=None)
    world[sd.DIALOGUE] = [default, system, *old]
    world[sd.SUBTITLES] = [widget]
    sd.found.clear()
    return widget


# Two presses: to the second subtitle, then to the end of the line
lilith = person(9.26, 1.0)
claptrap = person(8.73, playing=False, speaking=False)  # waiting for his turn
widget = scene(lilith, claptrap, shown=6.21, waiting=[2.05])
assert sd.on_skip() is Block
assert 7 < lilith[0].at < 7.21 and lilith[0].playing
assert 0 < widget.SubtitleLifetime < 0.05, "0 would freeze the subtitle"
scene(lilith, claptrap, shown=2.05)
assert sd.on_skip() is Block and not lilith[0].playing
assert claptrap[0].at == 0, "the next person's line is untouched"

# Nobody talking: Y still belongs to the game's text chat
scene()
assert sd.on_skip() is None
scene(person(2.0, callout=True))
assert sd.on_skip() is None, "enemies' shouts don't count"

# Finished speaking, but the subtitle is still up: clear it, and don't open the chat over it
widget = scene(person(4.0, playing=False, speaking=False), shown=1.34)
assert sd.on_skip() is Block and 0 < widget.SubtitleLifetime < 0.05

# Two people at once: the one whose subtitle is on screen
tannis, moxxi = person(20.0, 5.0), person(6.0, 1.0)
scene(tannis, moxxi, shown=3.0, waiting=[2.0])
sd.on_skip()
assert moxxi[0].at > 3 and tannis[0].at == 5.0

# A voice that doesn't say where it is, as recorded: 9 s, with 2.31 s after this subtitle
echo = person(9.0, tells=False)
scene(echo, shown=6.0, waiting=[2.15])
sd.on_skip()
assert abs(echo[0].at - 6.7) < 0.01
scene(echo, shown=2.15)
sd.on_skip()
assert not echo[0].playing

# Subtitles off: skips the whole line
quiet = person(8.0, 2.0)
scene(quiet)
assert sd.on_skip() is Block and not quiet[0].playing

# After travelling, the last map's dialogue is still around, empty or with someone who has gone
gone = person(5.0, playing=False)
scene(gone)
sd.on_skip()
before = world[sd.DIALOGUE][1]
for old in (before, named("Older", DialogThreads=[])):
    zane = person(9.26, 1.0)
    widget = scene(zane, shown=6.21, waiting=[2.05], old=[old])
    sd.found[sd.DIALOGUE] = [Weak(old)]
    assert sd.on_skip() is Block
    assert 7 < zane[0].at < 7.21, "the voice moves too, not only the subtitle"

# Pressing again in the same conversation doesn't search the whole game again
searches.clear()
widget.SubtitleLifetime = 6.0
zane[0].at = 1.0
assert sd.on_skip() is Block and not searches

# A map is loading, or something breaks: the key is left alone and the game carries on
world.clear()
sd.found.clear()
assert sd.on_skip() is None and not errors
world[sd.DIALOGUE] = [named("Broken")]
assert sd.on_skip() is None and len(errors) == 1
print("Skip Dialogue: all checks passed")
