"""Draws the markers in icons/. Run it with Python and Pillow after changing COLOURS or SHAPES."""

import math
import re
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
DARK = (12, 16, 22, 255)
WHITE = (255, 255, 255, 255)
SIZE = 512



def outline(shape: str, radius: float) -> list[tuple[float, float]]:
    """Corners of a shape that fills about the same space as a diamond of this radius."""
    corners, turn, size, down = {
        "diamond": (4, 0, 1.0, 0.0),
        "circle": (90, 0, 0.88, 0.0),
        "square": (4, 45, 1.1, 0.0),
        "triangle": (3, 0, 1.12, 0.07),
    }[shape]
    r, c = SIZE * radius * size, SIZE / 2
    angles = (math.radians(turn + 360 * k / corners) for k in range(corners))
    return [(c + r * math.sin(a), c + SIZE * down - r * math.cos(a)) for a in angles]


def draw(name: str, shape: str, rgb: tuple[int, ...], tracked: bool) -> None:
    edge = WHITE if tracked else DARK
    fill = (*rgb, 255)
    image = Image.new("RGBA", (SIZE, SIZE), (*edge[:3], 0))
    pen = ImageDraw.Draw(image)
    # The tracked mission's icon is bigger, with a white edge.
    rings = (
        [(0.49, WHITE), (0.41, DARK), (0.37, fill), (0.18, DARK), (0.10, WHITE)]
        if tracked
        else [(0.42, DARK), (0.36, fill), (0.17, DARK)]
    )
    for radius, shade in rings:
        pen.polygon(outline(shape, radius), fill=shade)
    ending = "_tracked" if tracked else ""
    image.resize((128, 128), Image.LANCZOS).save(HERE / "icons" / f"{name}_{shape}{ending}.png")


source = (HERE / "__init__.py").read_text(encoding="utf-8")
shapes = re.findall(r'"(\w+)"', re.search(r"^SHAPES = \((.*)\)", source, re.M)[1])
colours = re.findall(r'\("(\w+)", \((\d+), (\d+), (\d+)\)\)', source)
(HERE / "icons").mkdir(exist_ok=True)
for number, (name, *rgb) in enumerate(colours):
    # The main mission, first in the list, is always a diamond.
    for shape in shapes if number else shapes[:1]:
        for tracked in (False, True):
            draw(name, shape, tuple(map(int, rgb)), tracked)
