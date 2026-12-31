"""Checks which markers Mission Markers picks, using data read from the real game."""

import importlib.util
import sys
from pathlib import Path

path = Path(__file__).parents[1] / "mission_markers" / "logic.py"
spec = importlib.util.spec_from_file_location("logic", path)
logic = importlib.util.module_from_spec(spec)
sys.modules["logic"] = logic
spec.loader.exec_module(logic)
# The way to another map, including through a map in between
links = [("ToSac", "/Game/Prologue_P", "/Game/Sacrifice_P"), ("ToRec", "/Game/Prologue_P", "/Game/Rec_P"),
         ("Back", "/Game/Sacrifice_P", "/Game/Prologue_P"), ("ToFar", "/Game/Sacrifice_P", "/Game/Far_P")]
assert logic.first_exit(links, "/game/prologue_p", "/Game/Sacrifice_P") == "ToSac"
assert logic.first_exit(links, "/game/prologue_p", "/Game/Far_P") == "ToSac"
assert logic.first_exit(links, "/game/prologue_p", "/Game/Nowhere_P") is None
assert logic.first_exit(links, "/game/prologue_p", "/Game/Prologue_P") is None

# Markers get smaller as the minimap zooms out, but never too small to see
sizes = [logic.shrink(z) for z in (1, 2, 4, 8, 13, 20)]
assert sizes[0] == 1 and sizes == sorted(sizes, reverse=True) and 0.6 < sizes[2] < 0.65 and sizes[-1] == 0.4

assert logic.edge_size(115, 1) == 115 and logic.edge_size(55, 1) == 55
assert logic.edge_size(115, 4) == 71 and logic.edge_size(55, 4) == 40 and logic.edge_size(115, 20) == 46

# Your arrow: bigger, and it still looks more than half that size when zoomed right out
assert logic.arrow_on_minimap(1, 1) == logic.arrow_on_minimap(1, 5) == 1, "the game's own size"
assert abs(logic.arrow_on_minimap(2, 1) - 1.4) < 0.01 and logic.arrow_on_minimap(1.25, 1) == 1
assert abs(logic.arrow_on_minimap(2, 20) / 20 - 1.4 * 0.6) < 0.01

# Offers: only hidden when everything there has been done before
repeat = logic.only_a_repeat
assert repeat([("Mission_DynastyDash_Wetlands_Repeatable_C", True)], {"Mission_DynastyDash_Wetlands_C"})
assert not repeat([("Mission_DynastyDash_Desert_C", False)], set())
assert not repeat([("Mission_COVSlaughter1_C", True)], set()), "an arena you haven't done"
assert repeat([("Mission_COVSlaughter1_C", True)], {"Mission_COVSlaughter1_C"})
assert not repeat([("Mission_COVSlaughter1_C", True), ("New_C", False)], {"Mission_COVSlaughter1_C"})
assert not repeat([], set()) and not repeat([("", False)], set())

# Looks: the main mission is always 0, side missions differ and keep theirs
LOOKS = 17
first = logic.pick_looks([("Cult", True), ("Gold", False), ("Bad", False)], {}, LOOKS)
assert first == {"Cult": 0, "Gold": 1, "Bad": 2}
assert logic.pick_looks([("Next", True), ("Bad", False), ("New", False)], first, LOOKS) == {
    "Next": 0, "Bad": 2, "New": 1}
assert logic.pick_looks([("Bad", False)], {"Bad": 99}, LOOKS) == {"Bad": 1}

# One main and 16 side missions all look different. The main colour is never reused.
many = logic.pick_looks([("Main", True)] + [(f"S{i}", False) for i in range(16)], {}, LOOKS)
shown = {name: logic.look(number, 5, 4) for name, number in many.items()}
assert len(set(shown.values())) == 17
assert shown["Main"] == (0, 0) and all(c for name, (c, _) in shown.items() if name != "Main")
assert [shown[f"S{i}"] for i in range(5)] == [(1, 0), (2, 0), (3, 0), (4, 0), (1, 1)]
# Beyond that they repeat, evenly
crowd = logic.pick_looks([(f"S{i}", False) for i in range(20)], {}, LOOKS)
assert sorted(crowd.values()) == sorted([*range(1, 17), 1, 2, 3, 4])

# Every icon the mod can ask for exists
import re
mod = path.parent
source = (mod / "__init__.py").read_text(encoding="utf-8")
colours = re.findall(r'\("(\w+)", \(\d+, \d+, \d+\)\)', source)
shapes = re.findall(r'"(\w+)"', re.search(r"^SHAPES = \((.*)\)", source, re.M)[1])
assert (len(colours), len(shapes)) == (5, 4)
for number in range(LOOKS):
    c, s = logic.look(number, len(colours), len(shapes))
    for ending in ("", "_tracked"):
        icon = mod / "icons" / f"{colours[c]}_{shapes[s]}{ending}.png"
        assert icon.exists(), icon

# Many markers at one exit make a block, not a long line
spots = [logic.place_in_block(i, 4) for i in range(17)]
assert len(set(spots)) == 17 and max(x for x, _ in spots) == 3 and spots[0] == (0, 0)
# Several markers at one exit sit side by side on the minimap's edge, all at the same distance
import math
fan = [logic.fan_out((100, 200), (100, 90200), slot) for slot in range(5)]
assert fan[0] == (100, 90200), "the first points straight at it"
bearings = [round(math.degrees(math.atan2(x - 100, y - 200))) for x, y in fan]
assert sorted(bearings) == [-40, -20, 0, 20, 40], bearings
assert all(abs(math.dist((100, 200), p) - 90000) < 1 for p in fan)

# The closest marker is the biggest, and they shrink with distance but stay visible
size = logic.marker_size
assert size(8000, 8000) == 115 and size(16000, 8000) == 85
steps = [size(d, 5000) for d in range(5000, 200000, 5000)]
assert steps == sorted(steps, reverse=True) and min(steps) >= 55
assert size(0, 0) == 115 and size(300, 0) == 55, "standing on one doesn't break it"
print("Mission Markers: all checks passed")
