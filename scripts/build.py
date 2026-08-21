#!/usr/bin/env python3
"""Build the static website, its sitemap, and the social preview card."""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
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
ACCENT = "#2453a6"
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


def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def _write_if_changed(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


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


CARD_PORTRAIT_BOX = (790, 175, 1110, 495)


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


def _draw_monogram(draw: ImageDraw.ImageDraw, initials: str) -> None:
    """Draw a calm typographic mark when no portrait is available."""

    draw.rounded_rectangle(CARD_PORTRAIT_BOX, radius=28, fill="#e9eef7")
    draw.rounded_rectangle(CARD_PORTRAIT_BOX, radius=28, outline="#cfdaeb", width=2)
    font = _font(132, bold=True)
    box = draw.textbbox((0, 0), initials, font=font)
    x = 950 - (box[2] - box[0]) / 2 - box[0]
    y = 335 - (box[3] - box[1]) / 2 - box[1]
    draw.text((x, y), initials, font=font, fill=INK)
    draw.line((850, 452, 1050, 452), fill=ACCENT, width=4)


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

    draw.rectangle((0, 0, 16, CARD_SIZE[1]), fill=ACCENT)
    draw.line((78, 150, 700, 150), fill="#d3dded", width=2)

    name = _profile_text(profile, ("name",), "Mohammadamin Alibakhshi")
    initials = _profile_text(profile, ("initials",), "MA")
    tagline = _profile_text(
        profile, ("tagline",), "Computational mechanics and scientific machine learning."
    )
    role = _profile_text(profile, ("role",), "PhD Student and Research Assistant")
    affiliation = _profile_text(profile, ("affiliation",), "Oklahoma State University")
    website = _profile_text(profile, ("display_url", "url"), "aminbakhshi00.github.io")
    website = website.removeprefix("https://").removeprefix("http://").rstrip("/")

    portrait = find_portrait(profile)
    if not (portrait and _paste_portrait(card, portrait)):
        _draw_monogram(draw, initials)

    draw.text((78, 104), "PERSONAL WEBSITE", font=_font(23, bold=True), fill=ACCENT)

    name_font = _font(56, bold=True)
    y = 196
    for line in _wrap_text(draw, name, name_font, max_width=620, max_lines=2):
        draw.text((78, y), line, font=name_font, fill=INK)
        y += 68

    y = max(320, y + 20)
    tagline_font = _font(30)
    for line in _wrap_text(draw, tagline, tagline_font, max_width=630, max_lines=3):
        draw.text((78, y), line, font=tagline_font, fill=INK)
        y += 42

    detail_font = _font(22)
    draw.text((78, 496), f"{role} · {affiliation}", font=detail_font, fill=SLATE)
    draw.text((78, 538), website, font=detail_font, fill=ACCENT)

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
