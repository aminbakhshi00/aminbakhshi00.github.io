#!/usr/bin/env python3
"""Build the static website, its sitemap, and the social preview card."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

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
FONT_PATH = ROOT / "assets" / "fonts" / "mona-sans.woff2"
NIGHT, WHITE, SUN = "#0e0f13", "#ffffff", "#ffd23f"
WORLDS = ("#2a2bff", "#ff5a1f", "#17181c")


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


def _raised(text: str, drawing: bool = False) -> Markup:
    """Turn IW^{1,1} and a_{2} into raised and lowered type, for a page or a drawing."""

    parts = re.split(r"([\^_])\{(.+?)\}", text)
    out = [str(escape(parts[0]))]
    for mark, inner, after in zip(parts[1::3], parts[2::3], parts[3::3]):
        inner, after = escape(inner), escape(after)
        if not drawing:
            tag = "sup" if mark == "^" else "sub"
            out.append(f"<{tag}>{inner}</{tag}>{after}")
            continue
        shift = -0.42 if mark == "^" else 0.22  # in units of the full size
        small = f'<tspan font-size="68%" dy="{shift / 0.68:.2f}em">{inner}</tspan>'
        out.append(f'{small}<tspan dy="{-shift:.2f}em">{after or "&#8203;"}</tspan>')
    return Markup("".join(out))


def _away(url: str) -> Markup:
    """Attributes for a link: other sites open in a new tab, our own pages do not."""

    outside = url.startswith("http")
    return Markup(' target="_blank" rel="noopener noreferrer"' if outside else "")


def _asset(path: str) -> str:
    """The address of a style or script, with a code that changes when the file does.

    Browsers keep files for ten minutes on GitHub Pages. Without the code, a
    returning visitor gets a new page with old styles and scripts.
    """

    return f"{path}?v={hashlib.sha256((ROOT / path).read_bytes()).hexdigest()[:10]}"


def _import_map() -> Markup:
    """The same for scripts that load each other: an import map with every module."""

    modules = sorted((ROOT / "assets" / "js").glob("*.js"))
    paths = [module.relative_to(ROOT).as_posix() for module in modules]
    return Markup(json.dumps({"imports": {f"./{path}": f"./{_asset(path)}" for path in paths}}))


def _href(output: str) -> str:
    """A link to one of our pages. The home page is always "./", its only address."""

    return "./" if output == "index.html" else output


def _address(profile: dict[str, Any], page: dict[str, Any]) -> str:
    """The full address of a page, as search engines should list it."""

    url = profile["site"]["url"]
    return url if page["output"] == "index.html" else url + page["output"]


def _person(profile: dict[str, Any]) -> dict[str, Any]:
    site = profile["site"]
    portrait = find_portrait(profile)
    person = {
        "@type": "Person",
        "@id": site["url"] + "#person",
        "name": site["name"],
        "alternateName": site["also_known_as"],
        "url": site["url"],
        "description": site["description"],
        "email": f"mailto:{site['email']}",
        "jobTitle": site["role"],
        "affiliation": {"@type": "CollegeOrUniversity", "name": site["affiliation"]},
        "alumniOf": [
            {"@type": "CollegeOrUniversity", "name": name}
            for name in dict.fromkeys(item["institution"] for item in profile["education"])
            if name != site["affiliation"]
        ],
        "address": {
            "@type": "PostalAddress",
            "addressLocality": "Stillwater",
            "addressRegion": "Oklahoma",
            "addressCountry": "US",
        },
        "sameAs": [
            link["url"] for link in profile["links"] if not link["url"].startswith("mailto:")
        ],
        "knowsAbout": [work["name"] for work in profile["works"]],
    }
    if portrait:
        person["image"] = site["url"] + portrait["src"]
    return person


def _articles(profile: dict[str, Any], world: str | None = None) -> list[dict[str, Any]]:
    """The papers that are out: those with a `published_on` date."""

    site, articles = profile["site"], []
    for group in profile["publication_groups"]:
        for entry in group["entries"]:
            if not entry.get("published_on") or (world and entry.get("world") != world):
                continue
            # "Alibakhshi, M., & Khodabakhshi, P." is a list of "Family, I." names.
            names = re.findall(r"[^,&]+, (?:[A-Z]\. ?)+", entry["authors"])
            own = site["name"].split()[-1]
            articles.append(
                {
                    "@type": "ScholarlyArticle",
                    "@id": entry["url"],
                    "url": entry["url"],
                    "headline": entry["title"],
                    "datePublished": entry["published_on"],
                    "isPartOf": {"@type": "CreativeWork", "name": entry["published_in"]},
                    "author": [
                        {"@type": "Person", "@id": site["url"] + "#person", "name": site["name"]}
                        if name.strip().startswith(own)
                        else {"@type": "Person", "name": name.strip()}
                        for name in names
                    ],
                }
            )
    return articles


def structured_data(profile: dict[str, Any], page: dict[str, Any]) -> Markup:
    """Describe a page to search engines: the person, the site, the page, the papers."""

    site, url = profile["site"], _address(profile, page)
    home, person = page["output"] == "index.html", site["url"] + "#person"
    website = {
        "@type": "WebSite",
        "@id": site["url"] + "#website",
        "url": site["url"],
        "name": site["name"],
        "publisher": {"@id": person},
    }
    about = {
        "@type": "ProfilePage" if home else "WebPage",
        "@id": url,
        "url": url,
        "name": page["title"],
        "inLanguage": "en",
        "isPartOf": {"@id": website["@id"]},
        "mainEntity" if home else "author": {"@id": person},
    }
    graph = [about, website, _person(profile)]

    if page["id"] == "publications":
        graph += _articles(profile)
    if page.get("world"):
        about["description"] = page["description"]
        graph += _articles(profile, page["world"])
        research = next(item for item in profile["pages"] if item["id"] == "research")
        trail = [(research["nav"], _address(profile, research)), (page["name"], url)]
        graph.append(
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": place, "name": name, "item": item}
                    for place, (name, item) in enumerate(trail, 1)
                ],
            }
        )
    text = json.dumps(
        {"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, indent=1
    )
    return Markup(text.replace("<", "\\u003c"))


def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=select_autoescape(("html", "xml")),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    environment.filters.update(bold=_bold, away=_away, raised=_raised, href=_href)
    environment.globals.update(asset=_asset, import_map=_import_map)
    return environment


def _write_if_changed(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True


def _wording(html: str) -> str:
    """A page without the codes of its styles and scripts, to see if its text changed."""

    return re.sub(r"\?v=[0-9a-f]{10}", "", html)


def render_pages(profile: dict[str, Any]) -> tuple[list[Path], set[str]]:
    """Render every page to the repository root.

    Returns the files, and the names of those that say something new.
    """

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
    changed: set[str] = set()
    for page in [*nav_pages, *profile["works"], ERROR_PAGE]:
        name = "work.html" if page.get("world") else page["output"]
        template = environment.get_template(f"{name}.j2")
        rendered = template.render(
            **base_context,
            page=page,
            address=_address(profile, page),
            structured_data=structured_data(profile, page),
        )
        rendered = rendered.rstrip() + "\n"
        output = ROOT / page["output"]
        before = output.read_text(encoding="utf-8") if output.exists() else ""
        if _wording(before) != _wording(rendered):
            changed.add(page["output"])
        _write_if_changed(output, rendered)
        written.append(output)
    return written, changed


def render_sitemap(
    profile: dict[str, Any], changed: set[str], path: Path = SITEMAP_PATH
) -> Path:
    """List every page with the day it last changed.

    Search engines stop trusting the dates when all of them move with every build,
    so a page that did not change keeps the date it has.
    """

    today = date.today().isoformat()
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    dates = dict(re.findall(r"<loc>(.+?)</loc>\s*<lastmod>(.+?)</lastmod>", old))
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for page in [*profile["pages"], *profile["works"]]:
        location = _address(profile, page)
        day = today if page["output"] in changed else dates.get(location, today)
        lines += [
            "  <url>",
            f"    <loc>{location}</loc>",
            f"    <lastmod>{day}</lastmod>",
            "  </url>",
        ]
    lines.append("</urlset>")
    _write_if_changed(path, "\n".join(lines) + "\n")
    return path


def _font(size: float, weight: int = 820, width: int = 100) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT_PATH), size=size)
    font.set_variation_by_axes([width, weight])
    return font


def _draw_doors(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int]) -> None:
    """The three doors of the home page: a loop, a wave, and broken plies."""

    left, top, right, bottom = box
    wide = (right - left) / 3
    weight = round(wide * 0.066)
    y = bottom - (bottom - top) * 0.2
    draw.rectangle((left, top, right, bottom), fill=WORLDS[1])

    # A wave on its way out, or back.
    start = left + wide
    for step in range(1200):
        part = step / 1199
        height = math.sin(math.pi * part) ** 2 * (0.5 - 0.5 * math.cos(part * 5 * math.pi - 7))
        px, py = start + part * wide, y - (bottom - top) * 0.62 * height
        half = weight / 2
        draw.ellipse((px - half, py - half, px + half, py + half), fill=NIGHT)
    draw.rectangle((left, top, left + wide, bottom), fill=WORLDS[0])
    draw.rectangle((left + 2 * wide, top, right, bottom), fill=WORLDS[2])

    # A line that goes once around a circle.
    radius = (bottom - top) * 0.3
    x = left + wide * 0.5
    draw.rectangle((left, y - weight / 2, left + wide, y + weight / 2), fill=WHITE)
    reach = radius + weight / 2
    centre = y - radius
    draw.ellipse((x - reach, centre - reach, x + reach, centre + reach), outline=WHITE, width=weight)
    for step in range(14):
        angle = 2 * math.pi * step / 14
        size = weight * (0.2 + 0.13 * math.sin(step * 0.9))
        px, py = x + radius * math.cos(angle), centre + radius * math.sin(angle)
        draw.ellipse((px - size, py - size, px + size, py + size), fill=WORLDS[1])

    # Plies, broken one after another.
    start, space, bolt = left + 2 * wide, weight * 1.25, []
    for ply in range(6):
        level = y - ply * space
        jag = start + wide * (0.58 + (0.06 if ply % 2 else -0.03) + ply * 0.012)
        half = weight * 0.31
        shade = "#a9adb9" if ply % 2 else "#d5d7de"
        draw.rectangle((start, level - half, jag - weight * 0.7, level + half), fill=shade)
        draw.rectangle((jag + weight * 0.7, level - half, right, level + half), fill=shade)
        bolt.append((jag, level))
    bolt = [(bolt[0][0] - weight * 0.3, y + space), *bolt, (bolt[-1][0], bolt[-1][1] - space)]
    draw.line(bolt, fill=SUN, width=round(weight * 0.4), joint="curve")


def make_social_card(profile: dict[str, Any], path: Path = SOCIAL_CARD_PATH) -> Path:
    """Create a 1200x630 Open Graph image that matches the home page."""

    scale = 3  # drawn large, then reduced, so that curves come out smooth
    width, height = (side * scale for side in CARD_SIZE)
    card = Image.new("RGB", (width, height), WHITE)
    draw = ImageDraw.Draw(card)
    _draw_doors(draw, (0, round(height * 0.52), width, height))

    # Both lines of the name are stretched to the same width.
    measure, x, y = 790 * scale, 48 * scale, 42 * scale
    for line in profile["hello"]["name"]:
        size = 100 * measure / _font(100, width=line["stretch"]).getlength(line["text"])
        font = _font(size, width=line["stretch"])
        box = font.getbbox(line["text"])
        draw.text((x - box[0], y - box[1]), line["text"], font=font, fill=NIGHT)
        y += box[3] - box[1] + 14 * scale

    portrait = find_portrait(profile)
    if portrait:
        side = 210 * scale
        with Image.open(ROOT / portrait["src"]) as source:
            photo = source.convert("RGB")
        short = min(photo.size)
        photo = photo.crop((0, 0, short, short)).resize((side, side), Image.LANCZOS)
        mask = Image.new("L", (side, side), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, side - 1, side - 1), fill=255)
        card.paste(photo, (width - side - x, 54 * scale), mask)

    buffer = BytesIO()
    card.resize(CARD_SIZE, Image.LANCZOS).save(buffer, format="PNG", optimize=True)
    png = buffer.getvalue()

    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != png:
        path.write_bytes(png)
    return path


def build_site() -> list[Path]:
    profile = load_profile()
    outputs, changed = render_pages(profile)
    outputs.append(render_sitemap(profile, changed))
    outputs.append(make_social_card(profile))
    return outputs


def main() -> None:
    for output in build_site():
        print(f"Built {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
