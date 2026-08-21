#!/usr/bin/env python3
"""Rebuild the published portrait from the full-resolution source photo.

The source headshot was taken against a warm studio backdrop that clashes with
the site's cool palette. This lifts the subject off that backdrop, recomposes
the crop with proper headroom, and places it on a cool backdrop that matches the
page. Run it after replacing `content/portrait-source.png`:

    .venv/bin/python scripts/prepare_portrait.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "content" / "portrait-source.png"
OUTPUT = ROOT / "assets" / "images" / "portrait.jpg"

CANVAS = 960          # working size before the final downscale
PUBLISHED = 480       # displayed at 168 px, so this covers high-density screens
ZOOM = 1.08
HEADROOM = 0.10       # share of the frame left above the hair
BACKDROP_LIGHT = "#f4f8fd"
BACKDROP_EDGE = "#d7e2f1"
SENTINEL = (255, 0, 255)


def build_matte(source: Image.Image) -> Image.Image:
    """Return a soft alpha matte separating the subject from the backdrop."""

    blurred = source.filter(ImageFilter.GaussianBlur(1.0))
    arr = np.asarray(blurred, int)
    # The backdrop is warm (red clearly above blue); the shirt is neutral and
    # skin is both warmer and darker, so this cleanly picks seed points.
    warmth = arr[:, :, 0] - arr[:, :, 2]
    bright = arr[:, :, 0]

    width, height = source.size
    work = blurred.copy()
    seeds = [(x, 1) for x in range(0, width, 6)]
    seeds += [(x, height - 2) for x in range(0, width, 6)]
    seeds += [(1, y) for y in range(0, height, 6)]
    seeds += [(width - 2, y) for y in range(0, height, 6)]

    for x, y in seeds:
        if work.getpixel((x, y)) == SENTINEL:
            continue
        if not (16 <= warmth[y, x] <= 45 and bright[y, x] >= 175):
            continue
        # Each seed anchors on its own local tone, so the gradient across the
        # backdrop does not stop the fill part way down.
        ImageDraw.floodfill(work, (x, y), SENTINEL, thresh=30)

    background = np.all(np.asarray(work) == np.array(SENTINEL, np.uint8), axis=-1)

    # Grow a few pixels into anything still tinted like the backdrop. That
    # removes the warm rim around the hair without reaching the shirt, which is
    # further than that from any real background.
    grown = Image.fromarray(np.where(background, 255, 0).astype(np.uint8), "L").copy()
    for _ in range(2):
        grown = grown.filter(ImageFilter.MaxFilter(9))
    near_backdrop = (warmth >= 10) & (bright >= 165)
    background |= (np.asarray(grown) > 128) & near_backdrop

    matte = Image.fromarray(np.where(background, 0, 255).astype(np.uint8), "L").copy()
    return matte.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.9))


def cool_backdrop(size: int) -> Image.Image:
    """A soft studio sweep: lighter behind the head, cooler at the edges."""

    glow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(glow).ellipse(
        (int(size * 0.05), int(-size * 0.08), int(size * 0.95), int(size * 0.84)),
        fill=255,
    )
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.2))
    return Image.composite(
        Image.new("RGB", (size, size), BACKDROP_LIGHT),
        Image.new("RGB", (size, size), BACKDROP_EDGE),
        glow,
    )


def main() -> None:
    source = Image.open(SOURCE).convert("RGB")
    width, height = source.size
    matte = build_matte(source)

    solid = np.asarray(matte) > 128
    top = int(np.where(solid.any(axis=1))[0].min())
    head_band = solid[top : top + int(height * 0.28)]
    head_columns = np.where(head_band.any(axis=0))[0]
    head_centre = (head_columns.min() + head_columns.max()) / 2

    subject = source.copy()
    subject.putalpha(matte)
    subject = subject.resize((round(width * ZOOM), round(height * ZOOM)), Image.LANCZOS)

    card = cool_backdrop(CANVAS)
    card.paste(
        subject,
        (round(CANVAS / 2 - head_centre * ZOOM), round(CANVAS * HEADROOM - top * ZOOM)),
        subject,
    )
    card = card.resize((PUBLISHED, PUBLISHED), Image.LANCZOS)
    card.save(OUTPUT, "JPEG", quality=88, optimize=True, progressive=True)
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
