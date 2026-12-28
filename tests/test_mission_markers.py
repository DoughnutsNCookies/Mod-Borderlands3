"""Checks which markers Mission Markers picks, using data read from the real game."""

import importlib.util
import sys
from pathlib import Path

path = Path(__file__).parents[1] / "mission_markers" / "logic.py"
spec = importlib.util.spec_from_file_location("logic", path)
logic = importlib.util.module_from_spec(spec)
sys.modules["logic"] = logic
spec.loader.exec_module(logic)
C, M = logic.Condition, logic.Mission

# Bad Reception, with the laundry already searched
bad = M("Bad", objective_set="Search", finished={"Laundry"},
        objectives={"Satellite": False, "Laundry": True, "Tinfoil": False})
cult = M("Cult", main=True, objective_set="Go", objectives={"GoTo": False, "GetMap": False},
         chains=[["GoTo", "GetMap"]], target_map="/Game/Sacrifice_P")
missions = {"Bad": bad, "Cult": cult}
obj = lambda name, mission="Bad", **kw: C("objective", mission, name, **kw)
check = lambda c: logic.check(c, missions)

assert check(obj("Satellite")) == (True, "Bad")
assert check(obj("Laundry")) == (False, None), "finished objectives don't show"
assert check(obj("KillSal")) == (False, None), "later objectives don't show"
assert check(obj("Laundry", status=logic.COMPLETE)) == (True, None)
assert check(obj("X", "NotAccepted")) == (False, None)
assert check(C("unknown")) == (False, None)

# A chain is done in order
assert check(obj("GoTo", "Cult")) == (True, "Cult")
assert check(obj("GetMap", "Cult")) == (False, None)
cult.finished.add("GoTo")
assert check(obj("GetMap", "Cult")) == (True, "Cult")

# Later steps aren't listed in the set: finishing one starts the next
steps = M("Steps", objective_set="S", objectives={"Search": False}, chains=[["Search", "Break", "Get"]])
now = lambda: [n for n in ("Search", "Break", "Get") if steps.status(n) == logic.ACTIVE]
assert now() == ["Search"]
steps.finished.add("Search"); steps.objectives["Search"] = True
assert now() == ["Break"]
steps.finished.add("Break")
assert now() == ["Get"]
steps.finished.add("Get")
assert now() == []
steps.objectives = {"Other": False}; steps.finished = set()
assert now() == [], "a chain from another set doesn't count"

# Characters who matter to several missions
either = C("any", children=(obj("Old", "Done"), obj("KillSal"), obj("Tinfoil")))
assert check(either) == (True, "Bad")
both = C("all", children=(obj("Tinfoil"), obj("GetMap", "Cult", status=logic.COMPLETE, invert=True)))
assert check(both) == (True, "Bad")
assert check(C("all", children=(obj("Tinfoil"), obj("KillSal")))) == (False, None)
assert check(C("all")) == (False, None)
assert check(C("set", "Bad", "Search")) == (True, "Bad")
assert check(C("set", "Bad", "Later")) == (False, None)
assert check(obj("KillSal", invert=True)) == (True, None), "true, but nobody's objective"

# The way to another map, including through a map in between
links = [("ToSac", "/Game/Prologue_P", "/Game/Sacrifice_P"), ("ToRec", "/Game/Prologue_P", "/Game/Rec_P"),
         ("Back", "/Game/Sacrifice_P", "/Game/Prologue_P"), ("ToFar", "/Game/Sacrifice_P", "/Game/Far_P")]
assert logic.first_exit(links, "/game/prologue_p", "/Game/Sacrifice_P") == "ToSac"
assert logic.first_exit(links, "/game/prologue_p", "/Game/Far_P") == "ToSac"
assert logic.first_exit(links, "/game/prologue_p", "/Game/Nowhere_P") is None
assert logic.first_exit(links, "/game/prologue_p", "/Game/Prologue_P") is None

# Characters move during the story: the last place that applies is where they are now
done = lambda m, o: C("objective", m, o, status=logic.COMPLETE)
claptrap = [(done("Ep02", "Movie"), "Prologue"), (done("Ep05", "Takeoff"), "Sanctuary")]
finished = lambda name, *objectives: {name: M(name, active=False, finished=set(objectives))}
assert logic.whereabouts("Recruitment", claptrap, {}) == "Recruitment"
assert logic.whereabouts("Recruitment", claptrap, finished("Ep02", "Movie")) == "Prologue"
both_done = finished("Ep02", "Movie") | finished("Ep05", "Takeoff")
assert logic.whereabouts("Recruitment", claptrap, both_done) == "Sanctuary"
after = C("mission", "Ep02", status=logic.MISSION_COMPLETE)
assert logic.whereabouts("A", [(after, "B")], both_done) == "B"
assert logic.whereabouts("A", [(after, "B")], {"Ep02": M("Ep02")}) == "A"

# Finished missions count in conditions, but never get markers of their own
old = {"Old": M("Old", active=False, objective_set="Last", objectives={"Left": False}, finished={"Won"})}
assert logic.check(C("objective", "Old", "Left"), old) == (False, None)
assert logic.check(C("objective", "Old", "Won", status=logic.COMPLETE), old) == (True, None)
assert logic.check(C("objective", "Old", "Won", status=logic.COMPLETE, invert=True), old) == (False, None)
assert logic.check(C("set", "Old", "Last"), old) == (False, None)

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
