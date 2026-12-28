"""Works out damage per second. Plain Python, so it can be tested without the game."""

from __future__ import annotations

from collections import deque

# One big hit isn't a rate, so count at least this long.
SHORTEST = 1.0


class Meter:
    """While fighting, the damage of the last few seconds. Afterwards, the whole fight's average."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.hits: deque[tuple[float, float]] = deque()
        self.started = self.last = 0.0
        self.total = 0.0

    def hit(self, now: float, damage: float, window: float) -> None:
        if now < self.last:
            self.reset()  # the game's clock starts again with each map
        if not self.total or now - self.last > window:
            self.hits.clear()
            self.started, self.total = now, 0.0
        self.hits.append((now, damage))
        self.last = now
        self.total += damage

    def read(self, now: float, window: float) -> tuple[float, bool]:
        """Damage per second, and whether you're still fighting."""
        if now < self.last:
            self.reset()
        if not self.total:
            return 0.0, False
        if now - self.last > window:
            return self.total / max(self.last - self.started, SHORTEST), False
        while self.hits and now - self.hits[0][0] > window:
            self.hits.popleft()
        elapsed = min(max(now - self.started, SHORTEST), window)
        return sum(damage for _, damage in self.hits) / elapsed, True
