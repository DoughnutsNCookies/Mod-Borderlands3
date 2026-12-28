"""Draws the markers in icons/. Run it with Python and Pillow after changing COLOURS or SHAPES."""

import re
from pathlib import Path

from logic import RINGS, TRACKED_RINGS, outline
from PIL import Image, ImageDraw

HERE = Path(__file__).parent
DARK = (12, 16, 22, 255)
WHITE = (255, 255, 255, 255)
SIZE = 512


def draw(name: str, shape: str, rgb: tuple[int, ...], tracked: bool) -> None:
    edge = WHITE if tracked else DARK
    fill = (*rgb, 255)
    image = Image.new("RGBA", (SIZE, SIZE), (*edge[:3], 0))
    pen = ImageDraw.Draw(image)
    shades = {"dark": DARK, "white": WHITE, "fill": fill}
    for radius, part in TRACKED_RINGS if tracked else RINGS:
        corners = [(SIZE * (x + 0.5), SIZE * (y + 0.5)) for x, y in outline(shape, radius)]
        pen.polygon(corners, fill=shades[part])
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
