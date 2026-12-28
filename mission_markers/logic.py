"""Decides which markers to show. Plain Python, so it can be tested without the game."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

# The game's EMissionObjectiveStatus
NOT_STARTED, ACTIVE, DORMANT, COMPLETE = range(4)
MISSION_ACTIVE = 1
MISSION_COMPLETE = 2


@dataclass
class Mission:
    """An active or finished mission. Objectives are keyed by name."""

    name: str
    main: bool = False
    objective_set: str = ""
    # In the active set: name -> finished
    objectives: dict[str, bool] = field(default_factory=dict)
    finished: set[str] = field(default_factory=set)
    # Objectives in a chain are done one at a time, in this order.
    chains: list[list[str]] = field(default_factory=list)
    target_map: str | None = None
    active: bool = True

    def status(self, objective: str) -> int:
        if objective in self.finished:
            return COMPLETE
        if not self.active:
            return NOT_STARTED
        for chain in self.chains:
            # The set lists only the first step of a chain. Finishing a step starts the next.
            if objective in chain and any(o in self.objectives for o in chain):
                current = next(o for o in chain if o not in self.finished)
                return ACTIVE if objective == current else DORMANT
        return ACTIVE if objective in self.objectives else NOT_STARTED


@dataclass(frozen=True)
class Condition:
    """When a marker shows: a test of one objective or set, or a list of conditions."""

    kind: str  # "objective", "set", "mission", "all", "any", or "unknown"
    mission: str = ""
    name: str = ""
    status: int = ACTIVE
    invert: bool = False
    children: tuple[Condition, ...] = ()


def check(condition: Condition, missions: dict[str, Mission]) -> tuple[bool, str | None]:
    """Returns whether the marker should show, and which active mission it's for."""
    owner: str | None = None
    if condition.kind in ("all", "any"):
        results = [check(child, missions) for child in condition.children]
        test = all if condition.kind == "all" else any
        met = bool(results) and test(met for met, _ in results)
        owner = next((name for ok, name in results if ok and name), None)
    elif condition.kind == "unknown":
        return False, None
    else:
        mission = missions.get(condition.mission)
        if mission is None:
            met = False
        elif condition.kind == "mission":
            met = condition.status == (MISSION_ACTIVE if mission.active else MISSION_COMPLETE)
        elif condition.kind == "set":
            met = mission.active and (mission.objective_set == condition.name) == (condition.status == ACTIVE)
        else:
            met = mission.status(condition.name) == condition.status
        if met and mission.active and not condition.invert and condition.status == ACTIVE:
            owner = condition.mission
    if condition.invert:
        return not met, None
    return met, owner if met else None


def missions_in(condition: Condition) -> set[str]:
    found = {condition.mission} if condition.mission else set()
    return found.union(*(missions_in(c) for c in condition.children))


def whereabouts(
    default: str | None, places: Iterable[tuple[Condition, str]], missions: dict[str, Mission]
) -> str | None:
    """The map a character is in. They move during the story: the last place that applies is now."""
    current = default
    for condition, place in places:
        if check(condition, missions)[0]:
            current = place
    return current


def first_exit(links: Iterable[tuple[str, str, str]], start: str, goal: str) -> str | None:
    """The first exit to take from one map to another. Links are (exit, from map, to map)."""
    exits: dict[str, list[tuple[str, str]]] = {}
    for name, origin, destination in links:
        exits.setdefault(origin.lower(), []).append((name, destination.lower()))
    start, goal = start.lower(), goal.lower()
    seen = {start}
    queue: deque[tuple[str, str | None]] = deque([(start, None)])
    while queue:
        current, first = queue.popleft()
        if current == goal:
            return first
        for name, destination in exits.get(current, ()):
            if destination not in seen:
                seen.add(destination)
                queue.append((destination, first or name))
    return None


def pick_looks(active: list[tuple[str, bool]], saved: dict[str, int], count: int) -> dict[str, int]:
    """Gives each mission a look, by number. 0 is the main mission; side missions keep theirs."""
    chosen = {name: 0 for name, main in active if main}
    sides = [name for name, main in active if not main]
    for name in sides:
        number = saved.get(name)
        if number and 0 < number < count and number not in chosen.values():
            chosen[name] = number
    for name in sides:
        if name not in chosen:
            used = [chosen.get(n) for n in sides]
            chosen[name] = min(range(1, count), key=lambda c: (used.count(c), c))
    return chosen


def look(number: int, colours: int, shapes: int) -> tuple[int, int]:
    """Turns a look into a colour and a shape. Side missions use every colour before a new shape."""
    if number == 0:
        return 0, 0
    shape, colour = divmod(number - 1, colours - 1)
    return colour + 1, shape % shapes


def place_in_block(slot: int, across: int) -> tuple[int, int]:
    """Where a marker goes when several share a place: (column, row)."""
    return slot % across, slot // across


FAN_STEP = 20  # degrees


def fan_out(
    player: tuple[float, float], target: tuple[float, float], slot: int
) -> tuple[float, float]:
    """Where to put a marker so that several in the same direction sit side by side on the
    minimap's edge: the first goes straight ahead, then right, left, further right, and so on."""
    turn = FAN_STEP * ((slot + 1) // 2) * (1 if slot % 2 else -1)
    angle = math.radians(turn)
    dx, dy = target[0] - player[0], target[1] - player[1]
    return (
        player[0] + dx * math.cos(angle) - dy * math.sin(angle),
        player[1] + dx * math.sin(angle) + dy * math.cos(angle),
    )


BIGGEST, SMALLEST = 115, 55  # percent of the game's own size


def marker_size(distance: float, closest: float) -> int:
    """The closest marker is the biggest. One twice as far away is halfway to the smallest."""
    return round(SMALLEST + (BIGGEST - SMALLEST) * max(closest, 1.0) / max(distance, closest, 1.0))


# How icons look, from the outside in: (radius, part). The tracked mission's is bigger, with a white
# edge. A radius of 1 is the whole picture.
RINGS = ((0.42, "dark"), (0.36, "fill"), (0.17, "dark"))
TRACKED_RINGS = ((0.49, "white"), (0.41, "dark"), (0.37, "fill"), (0.18, "dark"), (0.10, "white"))


def outline(shape: str, radius: float, curve: int = 90) -> list[tuple[float, float]]:
    """Corners of a shape around (0, 0) that fills about the same space as a diamond of this size."""
    corners, turn, size, down = {
        "diamond": (4, 0, 1.0, 0.0),
        "circle": (curve, 0, 0.88, 0.0),
        "square": (4, 45, 1.1, 0.0),
        "triangle": (3, 0, 1.12, 0.07),
    }[shape]
    angles = (math.radians(turn + 360 * k / corners) for k in range(corners))
    return [(radius * size * math.sin(a), down - radius * size * math.cos(a)) for a in angles]
