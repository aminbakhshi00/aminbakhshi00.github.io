#!/usr/bin/env python3
"""Build the static website, its sitemap, and the social preview card."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
CONTENT_PATH = ROOT / "content" / "profile.yaml"
TEMPLATE_DIR = ROOT / "templates"
SOCIAL_CARD_PATH = ROOT / "assets" / "images" / "social-card.png"
SITEMAP_PATH = ROOT / "sitemap.xml"

# Rendered even though it is absent from the navigation: GitHub Pages serves it
# for unknown paths.
ERROR_PAGE = {
    "id": "404",
    "output": "404.html",
    "nav": "Not found",
    "title": "Page not found",
    "heading": "Page not found",
    "intro": "The page you asked for is not here. It may have been renamed, "
    "or the link that brought you here may be out of date.",
}

PORTRAIT_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".avif")
PORTRAIT_MAX_WIDTH = 720

CARD_SIZE = (1200, 630)
INK = "#0e1a2b"
SLATE = "#5b6979"
PAPER = "#f7f9fc"


def load_profile(path: Path = CONTENT_PATH) -> dict[str, Any]:
    """Load the profile mapping used by the templates and the social card."""

    if not path.is_file():
        raise FileNotFoundError(f"Profile data not found: {path}")

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Profile data must be a YAML mapping: {path}")
    return data


def find_portrait(profile: dict[str, Any]) -> dict[str, Any] | None:
    """Return portrait details when a photo has been added, otherwise None.

    The configured path is tried first, then the same stem with the other
    common image suffixes, so dropping in `portrait.png` also works.
    """

    configured = str(profile.get("site", {}).get("portrait", "")).strip()
    if not configured:
        return None

    candidates = [ROOT / configured]
    stem = (ROOT / configured).with_suffix("")
    candidates.extend(stem.with_suffix(suffix) for suffix in PORTRAIT_SUFFIXES)

    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            with Image.open(candidate) as image:
                width, height = image.size
        except OSError:
            continue
        if width > PORTRAIT_MAX_WIDTH:
            height = round(height * PORTRAIT_MAX_WIDTH / width)
            width = PORTRAIT_MAX_WIDTH
        return {
            "src": candidate.relative_to(ROOT).as_posix(),
            "width": width,
            "height": height,
        }
    return None


def _bold(text: str) -> Markup:
    """Turn **double stars** into bold text; everything else is escaped."""

    return Markup(re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", str(escape(text))))


def _away(url: str) -> Markup:
    """Attributes for a link: other sites open in a new tab, our own pages do not."""

    outside = url.startswith("http")
    return Markup(' target="_blank" rel="noopener noreferrer"' if outside else "")


def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    environment.filters.update(bold=_bold, away=_away)
    return environment


def _write_if_changed(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


def collect_topics(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """Tags shared by at least two research entries, most common first."""

    entries = [
        *profile.get("research_areas", []),
        *(
            project
            for group in profile.get("project_groups", [])
            for project in group["projects"]
        ),
    ]
    counts = Counter(tag for entry in entries for tag in entry.get("tags", []))
    return [
        {"name": name, "count": count}
        for name, count in counts.most_common()
        if count > 1
    ]


def render_pages(profile: dict[str, Any]) -> list[Path]:
    """Render every navigation page plus the 404 page to the repository root."""

    environment = _environment()
    nav_pages = profile.get("pages") or []
    if not nav_pages:
        raise ValueError("Profile data must define at least one page")

    scholar_url = next(
        (
            link["url"]
            for link in profile.get("links", [])
            if "scholar.google" in str(link.get("url", ""))
        ),
        profile["site"]["url"],
    )

    base_context = dict(profile)
    base_context.update(
        {
            "profile": profile,
            "pages": nav_pages,
            "portrait": find_portrait(profile),
            "scholar_url": scholar_url,
            "topics": collect_topics(profile),
            "build_year": date.today().year,
        }
    )

    written: list[Path] = []
    for page in [*nav_pages, ERROR_PAGE]:
        template = environment.get_template(f"{page['output']}.j2")
        rendered = template.render(**base_context, page=page).rstrip() + "\n"
        output = ROOT / page["output"]
        _write_if_changed(output, rendered)
        written.append(output)
    return written


def render_sitemap(profile: dict[str, Any], path: Path = SITEMAP_PATH) -> Path:
    """Keep the sitemap in step with the rendered navigation pages."""

    base = profile["site"]["url"]
    today = date.today().isoformat()
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for page in profile.get("pages") or []:
        location = base if page["output"] == "index.html" else base + page["output"]
        lines += [
            "  <url>",
            f"    <loc>{location}</loc>",
            f"    <lastmod>{today}</lastmod>",
            "  </url>",
        ]
    lines.append("</urlset>")
    _write_if_changed(path, "\n".join(lines) + "\n")
    return path


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    filenames = (
        "Inter-Bold.ttf" if bold else "Inter-Regular.ttf",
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


CARD_PORTRAIT_BOX = (882, 62, 1122, 302)


def _paste_portrait(card: Image.Image, portrait: dict[str, Any]) -> bool:
    """Place the portrait on the card with rounded corners, if one exists."""

    left, top, right, bottom = CARD_PORTRAIT_BOX
    size = (right - left, bottom - top)
    try:
        with Image.open(ROOT / portrait["src"]) as source:
            photo = source.convert("RGB")
    except OSError:
        return False

    side = min(photo.size)
    crop_left = (photo.width - side) // 2
    crop_top = (photo.height - side) // 2
    photo = photo.crop(
        (crop_left, crop_top, crop_left + side, crop_top + side)
    ).resize(size, Image.LANCZOS)

    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=28, fill=255)
    card.paste(photo, (left, top), mask)
    return True


def _draw_word(card: Image.Image, word: str) -> None:
    """Set the home page word in dots along the lower edge of the card."""

    pitch = 9
    left, top, width = 78, 366, CARD_SIZE[0] - 156
    font = _font(400, bold=True)
    box = font.getbbox(word)
    sheet = Image.new("L", (box[2] - box[0], box[3] - box[1]), 0)
    ImageDraw.Draw(sheet).text((-box[0], -box[1]), word, font=font, fill=255)
    cols = width // pitch
    rows = round(cols * sheet.height / sheet.width)
    cells = sheet.resize((cols, rows), Image.BOX)

    # Draw large and reduce, so that the dots come out smooth.
    scale = 4
    dots = Image.new("L", (cols * pitch * scale, rows * pitch * scale), 0)
    brush = ImageDraw.Draw(dots)
    for index, value in enumerate(cells.tobytes()):
        radius = (value / 255) ** 0.5 * pitch * scale * 0.47
        if radius < scale:
            continue
        x = (index % cols + 0.5) * pitch * scale
        y = (index // cols + 0.5) * pitch * scale
        brush.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    dots = dots.resize((cols * pitch, rows * pitch), Image.LANCZOS)
    card.paste(Image.new("RGB", dots.size, INK), (left, top), dots)


def _draw_monogram(draw: ImageDraw.ImageDraw, initials: str) -> None:
    """Draw a calm typographic mark when no portrait is available."""

    draw.rounded_rectangle(CARD_PORTRAIT_BOX, radius=28, fill="#e9eef7")
    draw.rounded_rectangle(CARD_PORTRAIT_BOX, radius=28, outline="#cfdaeb", width=2)
    font = _font(108, bold=True)
    box = draw.textbbox((0, 0), initials, font=font)
    left, top, right, bottom = CARD_PORTRAIT_BOX
    x = (left + right) / 2 - (box[2] - box[0]) / 2 - box[0]
    y = (top + bottom) / 2 - (box[3] - box[1]) / 2 - box[1]
    draw.text((x, y), initials, font=font, fill=INK)


def _profile_text(profile: dict[str, Any], keys: Iterable[str], fallback: str) -> str:
    site = profile.get("site", {})
    for key in keys:
        value = site.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())
    return fallback


def make_social_card(profile: dict[str, Any], path: Path = SOCIAL_CARD_PATH) -> Path:
    """Create a 1200x630 Open Graph image with stable pixels."""

    card = Image.new("RGB", CARD_SIZE, PAPER)
    draw = ImageDraw.Draw(card)

    name = _profile_text(profile, ("name",), "Mohammadamin Alibakhshi")
    initials = _profile_text(profile, ("initials",), "MA")
    tagline = _profile_text(
        profile, ("tagline",), "Computational mechanics and scientific machine learning."
    )
    role = _profile_text(profile, ("role",), "PhD Student and Research Assistant")
    affiliation = _profile_text(profile, ("affiliation",), "Oklahoma State University")

    portrait = find_portrait(profile)
    if not (portrait and _paste_portrait(card, portrait)):
        _draw_monogram(draw, initials)

    name_font = _font(62, bold=True)
    y = 62
    for line in _wrap_text(draw, name, name_font, max_width=720, max_lines=2):
        draw.text((78, y), line, font=name_font, fill=INK)
        y += 72

    y += 18
    tagline_font = _font(27)
    for line in _wrap_text(draw, tagline, tagline_font, max_width=790, max_lines=2):
        draw.text((78, y), line, font=tagline_font, fill=INK)
        y += 40
    draw.text((78, y + 6), f"{role} · {affiliation}", font=_font(22), fill=SLATE)

    _draw_word(card, profile["field"]["word"])

    buffer = BytesIO()
    card.save(buffer, format="PNG", optimize=True, compress_level=9)
    png = buffer.getvalue()

    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != png:
        path.write_bytes(png)
    return path


def build_site() -> list[Path]:
    profile = load_profile()
    outputs = render_pages(profile)
    outputs.append(render_sitemap(profile))
    outputs.append(make_social_card(profile))
    return outputs


def main() -> None:
    for output in build_site():
        print(f"Built {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
