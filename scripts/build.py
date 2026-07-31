#!/usr/bin/env python3
"""Build the static website and its deterministic social preview card."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
CONTENT_PATH = ROOT / "content" / "profile.yaml"
TEMPLATE_DIR = ROOT / "templates"
TEMPLATE_NAME = "index.html.j2"
OUTPUT_PATH = ROOT / "index.html"
SOCIAL_CARD_PATH = ROOT / "assets" / "images" / "social-card.png"

CARD_SIZE = (1200, 630)
INK = "#102338"
BLUE = "#315BCE"
TEAL = "#4E8C82"
PAPER = "#F6F3EC"
MUTED = "#596874"


def load_profile(path: Path = CONTENT_PATH) -> dict[str, Any]:
    """Load the profile mapping used by both the template and social card."""

    if not path.is_file():
        raise FileNotFoundError(f"Profile data not found: {path}")

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Profile data must be a YAML mapping: {path}")
    return data


def _nested_value(data: dict[str, Any], path: Iterable[str]) -> Any:
    value: Any = data
    for key in path:
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def _first_text(
    data: dict[str, Any], paths: Iterable[tuple[str, ...]], fallback: str
) -> str:
    for path in paths:
        value = _nested_value(data, path)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return fallback


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    filenames = (
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
    )
    directories = (
        ROOT / "assets" / "fonts",
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/truetype/liberation2"),
    )
    for directory in directories:
        for filename in filenames:
            candidate = directory / filename
            if candidate.is_file():
                return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default(size=size)


def _ellipsize(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> str:
    suffix = "…"
    candidate = text.rstrip()
    while candidate and draw.textbbox((0, 0), candidate + suffix, font=font)[2] > max_width:
        candidate = candidate[:-1].rstrip()
    return candidate + suffix if candidate else suffix


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []

    while words:
        word = words.pop(0)
        candidate = " ".join((*current, word))
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
            lines.append(" ".join(current))
            current = [word]
            if len(lines) == max_lines:
                remainder = " ".join((lines[-1], *current, *words))
                lines[-1] = _ellipsize(draw, remainder, font, max_width)
                return lines
        else:
            current.append(word)

    if current:
        lines.append(" ".join(current))
    return lines[:max_lines]


def _draw_reversible_field(draw: ImageDraw.ImageDraw) -> None:
    """Draw a deterministic lattice motif without random state."""

    draw.rounded_rectangle((770, 66, 1138, 564), radius=38, fill="#E8ECE8")
    draw.arc((812, 132, 1100, 420), start=34, end=326, fill=BLUE, width=5)
    draw.arc((850, 170, 1062, 382), start=205, end=515, fill=TEAL, width=3)

    for row in range(7):
        for column in range(5):
            x = 824 + column * 67 + (row % 2) * 12
            y = 112 + row * 65
            phase = (row * 3 + column * 5) % 4
            radius = (5, 7, 10, 6)[phase]
            fill = (BLUE, TEAL, "#8290A0", INK)[phase]
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=fill)

    # A paired arrow suggests forward and reverse evolution.
    draw.line((842, 500, 1038, 500), fill=INK, width=4)
    draw.polygon(((1038, 500), (1018, 489), (1018, 511)), fill=INK)
    draw.line((1038, 526, 842, 526), fill=TEAL, width=4)
    draw.polygon(((842, 526), (862, 515), (862, 537)), fill=TEAL)


def make_social_card(profile: dict[str, Any], path: Path = SOCIAL_CARD_PATH) -> Path:
    """Create a 1200x630 Open Graph image with stable pixels and metadata."""

    card = Image.new("RGB", CARD_SIZE, PAPER)
    draw = ImageDraw.Draw(card)

    # Fine rules add depth while retaining a lightweight editorial appearance.
    for y in range(CARD_SIZE[1]):
        ratio = y / (CARD_SIZE[1] - 1)
        red = round(246 - 7 * ratio)
        green = round(243 - 5 * ratio)
        blue = round(236 - 1 * ratio)
        draw.line((0, y, CARD_SIZE[0], y), fill=(red, green, blue))
    draw.rectangle((0, 0, 18, CARD_SIZE[1]), fill=BLUE)
    draw.line((76, 72, 716, 72), fill="#CCD3D6", width=2)
    _draw_reversible_field(draw)

    name = _first_text(
        profile,
        (
            ("social_card", "name"),
            ("site", "name"),
            ("person", "name"),
            ("identity", "name"),
            ("site", "name"),
            ("name",),
        ),
        "Mohammadamin Alibakhshi",
    )
    headline = _first_text(
        profile,
        (
            ("social_card", "headline"),
            ("site", "tagline"),
            ("hero", "headline"),
            ("person", "headline"),
            ("site", "tagline"),
            ("headline",),
            ("tagline",),
        ),
        "Computational mechanics · Scientific machine learning",
    )
    affiliation = _first_text(
        profile,
        (
            ("social_card", "affiliation"),
            ("site", "affiliation"),
            ("person", "affiliation"),
            ("site", "affiliation"),
            ("site", "role"),
            ("affiliation",),
        ),
        "Civil Engineering · Oklahoma State University",
    )
    website = _first_text(
        profile,
        (
            ("social_card", "website"),
            ("site", "display_url"),
            ("site", "url"),
            ("website",),
        ),
        "aminbakhshi00.github.io",
    ).removeprefix("https://").removeprefix("http://").rstrip("/")

    label_font = _font(24, bold=True)
    name_font = _font(58, bold=True)
    headline_font = _font(31)
    detail_font = _font(22)

    draw.text((78, 106), "RESEARCH PROFILE", font=label_font, fill=BLUE)
    name_lines = _wrap_text(draw, name, name_font, max_width=620, max_lines=2)
    name_y = 158
    for line in name_lines:
        draw.text((76, name_y), line, font=name_font, fill=INK)
        name_y += 70

    headline_y = max(316, name_y + 24)
    for line in _wrap_text(draw, headline, headline_font, max_width=630, max_lines=3):
        draw.text((78, headline_y), line, font=headline_font, fill=INK)
        headline_y += 43

    draw.text((78, 510), affiliation, font=detail_font, fill=MUTED)
    draw.text((78, 552), website, font=detail_font, fill=TEAL)

    buffer = BytesIO()
    card.save(buffer, format="PNG", optimize=True, compress_level=9)
    png = buffer.getvalue()

    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != png:
        path.write_bytes(png)
    return path


def render_index(profile: dict[str, Any], path: Path = OUTPUT_PATH) -> Path:
    """Render the Jinja template to the repository-root Pages entrypoint."""

    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    template = environment.get_template(TEMPLATE_NAME)

    # Top-level YAML keys remain convenient in templates, while `profile` and
    # `content` always expose the complete source mapping.
    context = dict(profile)
    context["content"] = profile
    context["profile"] = profile
    rendered = template.render(**context).rstrip() + "\n"

    if not path.exists() or path.read_text(encoding="utf-8") != rendered:
        path.write_text(rendered, encoding="utf-8", newline="\n")
    return path


def build_site() -> tuple[Path, Path]:
    profile = load_profile()
    card_path = make_social_card(profile)
    index_path = render_index(profile)
    return index_path, card_path


def main() -> None:
    index_path, card_path = build_site()
    print(f"Built {index_path.relative_to(ROOT)}")
    print(f"Built {card_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
