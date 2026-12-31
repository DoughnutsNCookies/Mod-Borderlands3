"""Decides which markers to show. Plain Python, so it can be tested without the game."""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

MISSION_ACTIVE, MISSION_COMPLETE = 1, 2  # the game's EMissionStatus


@dataclass
class Mission:
    """An active mission."""

    name: str
    main: bool = False
    target_map: str | None = None


def shrink(zoomed: float) -> float:
    """How big a marker looks on a minimap that shows this many times more than normal."""
    return max(zoomed**-0.35, 0.4)


def edge_size(percent: int, zoomed: float) -> int:
    """The same for a marker on the minimap's edge, which is drawn at this size when it isn't zoomed."""
    return max(round(percent * shrink(zoomed)), min(percent, 40))


def arrow_on_minimap(size: float, zoomed: float) -> float:
    """How much bigger to draw your arrow there. It's part of the map, so zooming out shrinks it unless
    it grows as well. The minimap is small, so it gets less of the extra size than the big map."""
    if size == 1:
        return 1.0
    return max(size * 0.7, 1.0) * zoomed * max(zoomed**-0.2, 0.6)


def only_a_repeat(offered: list[tuple[str, bool]], finished: set[str]) -> bool:
    """Whether everything on offer here is something you've done before. Offers are (mission, whether the
    game lets you repeat it). It lets you repeat arenas and raids too, and those are new the first time.
    Others have a separate mission for the repeats, which only comes up after the real one."""
    return bool(offered) and all(
        repeatable and (name in finished or "_Repeatable" in name) for name, repeatable in offered
    )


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
