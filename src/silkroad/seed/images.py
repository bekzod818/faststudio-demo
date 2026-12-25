"""Placeholder pictures drawn locally: simple patterns, no photographs.

Each craft gets its own motif (ceramic rosettes, suzani medallions, ikat
stripes, jewelry rings, woodwork grids, spice dots) in colors picked by the
seeded random generator, so the same seed always draws the same images.
"""

from __future__ import annotations

import io
import random
from collections.abc import Callable

from PIL import Image, ImageDraw

SIZE = 192
PALETTES = (
    ((11, 110, 138), (240, 179, 90), (252, 252, 252)),
    ((150, 40, 50), (233, 196, 106), (250, 246, 236)),
    ((38, 70, 83), (42, 157, 143), (244, 241, 222)),
    ((94, 48, 35), (204, 120, 92), (250, 240, 228)),
    ((61, 52, 139), (118, 120, 237), (247, 247, 255)),
    ((52, 78, 65), (163, 177, 138), (240, 244, 236)),
)

Draw = Callable[[ImageDraw.ImageDraw, random.Random, tuple[tuple[int, int, int], ...]], None]


def _rosettes(
    d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]
) -> None:
    for radius in range(90, 10, -rng.randint(12, 20)):
        color = p[0] if radius // 10 % 2 else p[1]
        d.ellipse((96 - radius, 96 - radius, 96 + radius, 96 + radius), outline=color, width=6)


def _medallions(
    d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]
) -> None:
    for _ in range(rng.randint(3, 6)):
        x, y, r = rng.randint(20, 172), rng.randint(20, 172), rng.randint(14, 34)
        d.ellipse((x - r, y - r, x + r, y + r), fill=p[0])
        d.ellipse((x - r // 2, y - r // 2, x + r // 2, y + r // 2), fill=p[1])


def _stripes(
    d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]
) -> None:
    x = 0
    while x < SIZE:
        width = rng.randint(8, 24)
        wobble = rng.randint(-6, 6)
        d.polygon(
            [(x, 0), (x + width, 0), (x + width + wobble, SIZE), (x + wobble, SIZE)],
            fill=p[rng.randint(0, 1)],
        )
        x += width + rng.randint(4, 14)


def _rings(d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]) -> None:
    for _ in range(rng.randint(2, 4)):
        x, y, r = rng.randint(50, 142), rng.randint(50, 142), rng.randint(20, 40)
        d.ellipse((x - r, y - r, x + r, y + r), outline=p[1], width=8)
        d.ellipse((x - 6, y - r - 6, x + 6, y - r + 6), fill=p[0])


def _grid(d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]) -> None:
    step = rng.choice((24, 32, 48))
    for i in range(0, SIZE, step):
        d.line((i, 0, i, SIZE), fill=p[0], width=4)
        d.line((0, i, SIZE, i), fill=p[0], width=4)
        d.rectangle((i + 8, i + 8, i + step - 8, i + step - 8), outline=p[1], width=3)


def _dots(d: ImageDraw.ImageDraw, rng: random.Random, p: tuple[tuple[int, int, int], ...]) -> None:
    for _ in range(rng.randint(40, 80)):
        x, y, r = rng.randint(0, SIZE), rng.randint(0, SIZE), rng.randint(3, 9)
        d.ellipse((x - r, y - r, x + r, y + r), fill=p[rng.randint(0, 1)])


MOTIFS: dict[str, Draw] = {
    "Ceramics": _rosettes,
    "Suzani": _medallions,
    "Ikat and atlas": _stripes,
    "Jewelry": _rings,
    "Woodwork": _grid,
    "Spices": _dots,
}


def draw(motif: str, rng: random.Random) -> bytes:
    """A PNG of ``SIZE`` pixels square for the given craft."""
    palette = rng.choice(PALETTES)
    image = Image.new("RGB", (SIZE, SIZE), palette[2])
    MOTIFS[motif](ImageDraw.Draw(image), rng, palette)
    buffer = io.BytesIO()
    image.quantize(colors=8).save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def logo(rng: random.Random) -> bytes:
    """A seller logo: two discs on a light square."""
    palette = rng.choice(PALETTES)
    image = Image.new("RGB", (128, 128), palette[2])
    d = ImageDraw.Draw(image)
    d.ellipse((14, 14, 114, 114), fill=palette[0])
    d.ellipse((44, 44, 84, 84), fill=palette[1])
    buffer = io.BytesIO()
    image.quantize(colors=4).save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
