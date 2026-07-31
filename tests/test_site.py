"""Structural, asset, accessibility, and responsive checks for the site."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest
from axe_playwright_python.sync_playwright import Axe
from bs4 import BeautifulSoup, Tag
from PIL import Image
from playwright.sync_api import Browser, Page


ROOT = Path(__file__).resolve().parents[1]
INDEX_PATH = ROOT / "index.html"
BUILD_SCRIPT = ROOT / "scripts" / "build.py"
LOCAL_BROWSERS = ROOT / ".venv" / "pw-browsers"
if LOCAL_BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(LOCAL_BROWSERS))


class QuietRequestHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session", autouse=True)
def build_site() -> None:
    subprocess.run(
        [sys.executable, str(BUILD_SCRIPT)],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def soup(build_site: None) -> BeautifulSoup:
    return BeautifulSoup(INDEX_PATH.read_text(encoding="utf-8"), "html.parser")


@pytest.fixture(scope="session")
def site_url(build_site: None) -> str:
    handler = partial(QuietRequestHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        yield f"http://{host}:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _normalized_text(soup: BeautifulSoup) -> str:
    return " ".join(soup.get_text(" ", strip=True).lower().split())


def _local_path(url: str) -> Path | None:
    parsed = urlparse(url)
    if parsed.scheme or parsed.netloc or url.startswith(("#", "mailto:", "tel:")):
        return None
    path = unquote(parsed.path)
    if not path or path == "/":
        return INDEX_PATH
    return ROOT / path.lstrip("/")


def _document_urls(soup: BeautifulSoup) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    for tag in soup.find_all(True):
        for attribute in ("href", "src", "poster"):
            value = tag.get(attribute)
            if isinstance(value, str) and value.strip():
                urls.append((tag.name, value.strip()))
        srcset = tag.get("srcset")
        if isinstance(srcset, str):
            for candidate in srcset.split(","):
                url = candidate.strip().split(" ", 1)[0]
                if url:
                    urls.append((tag.name, url))
    return urls


def test_identity_and_research_content(soup: BeautifulSoup) -> None:
    text = _normalized_text(soup)
    required_phrases = (
        "mohammadamin alibakhshi",
        "oklahoma state university",
        "computational mechanics",
        "scientific machine learning",
        "bit-reversible",
    )
    missing = [phrase for phrase in required_phrases if phrase not in text]
    assert not missing, f"Missing CV-derived content: {missing}"

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    assert "Alibakhshi" in title


def test_semantic_document_structure(soup: BeautifulSoup) -> None:
    html = soup.find("html")
    assert isinstance(html, Tag) and str(html.get("lang", "")).startswith("en")
    assert soup.find("meta", attrs={"name": "viewport"}) is not None
    assert soup.find("meta", attrs={"name": "description"}) is not None

    for landmark in ("header", "nav", "main", "footer"):
        assert soup.find(landmark) is not None, f"Missing <{landmark}> landmark"

    headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
    assert len(soup.find_all("h1")) == 1
    levels = [int(heading.name[1]) for heading in headings]
    assert all(current <= previous + 1 for previous, current in zip(levels, levels[1:]))

    main = soup.find("main")
    assert isinstance(main, Tag) and main.get("id")
    skip_link = soup.find("a", href=f"#{main['id']}")
    assert skip_link is not None and "skip" in skip_link.get_text(" ", strip=True).lower()

    for image in soup.find_all("img"):
        assert image.has_attr("alt"), f"Image lacks alt text: {image}"
        assert image.get("width") and image.get("height"), (
            f"Image lacks intrinsic dimensions: {image}"
        )

    for button in soup.find_all("button"):
        accessible_name = button.get_text(" ", strip=True) or button.get("aria-label")
        assert accessible_name, f"Button lacks an accessible name: {button}"


def test_links_are_safe_and_resolvable(soup: BeautifulSoup) -> None:
    ids = {str(tag["id"]) for tag in soup.find_all(id=True)}
    failures: list[str] = []

    for tag_name, url in _document_urls(soup):
        if url.startswith("#"):
            if url != "#" and unquote(url[1:]) not in ids:
                failures.append(f"{tag_name}: missing fragment target {url}")
            continue

        parsed = urlparse(url)
        if parsed.scheme == "http":
            failures.append(f"{tag_name}: insecure external URL {url}")

        local_path = _local_path(url)
        if local_path is not None and not local_path.is_file():
            failures.append(f"{tag_name}: missing local asset {url}")

    for anchor in soup.find_all("a", target="_blank"):
        rel = set(anchor.get("rel", []))
        if "noopener" not in rel:
            failures.append(f"a: target=_blank lacks rel=noopener ({anchor.get('href')})")

    assert not failures, "\n".join(failures)


def test_core_assets_and_social_card(soup: BeautifulSoup) -> None:
    local_styles = [
        _local_path(str(link.get("href")))
        for link in soup.find_all("link", rel=lambda value: value and "stylesheet" in value)
        if link.get("href")
    ]
    local_scripts = [
        _local_path(str(script.get("src")))
        for script in soup.find_all("script", src=True)
    ]
    assert any(path and path.is_file() for path in local_styles), "No local stylesheet"
    assert any(path and path.is_file() for path in local_scripts), "No local JavaScript"

    social_card = ROOT / "assets" / "images" / "social-card.png"
    assert social_card.is_file()
    with Image.open(social_card) as image:
        assert image.size == (1200, 630)
        assert image.mode == "RGB"

    og_image = soup.find("meta", attrs={"property": "og:image"})
    assert og_image is not None and og_image.get("content")
    assert (ROOT / "robots.txt").is_file()
    assert (ROOT / "sitemap.xml").is_file()


def _open_page_without_errors(page: Page, site_url: str) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on(
        "console",
        lambda message: console_errors.append(message.text)
        if message.type == "error"
        else None,
    )
    page.on("pageerror", lambda error: page_errors.append(str(error)))

    response = page.goto(site_url, wait_until="networkidle")
    assert response is not None and response.ok
    assert not console_errors, f"Browser console errors: {console_errors}"
    assert not page_errors, f"Unhandled page errors: {page_errors}"


@pytest.mark.parametrize(
    ("width", "height"),
    ((320, 568), (390, 844), (768, 1024), (1440, 900)),
)
def test_responsive_layout_has_no_horizontal_overflow(
    page: Page, site_url: str, width: int, height: int
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    _open_page_without_errors(page, site_url)
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 1, f"Horizontal overflow at {width}x{height}: {overflow}px"


@pytest.mark.parametrize("color_scheme", ("light", "dark"))
def test_automated_accessibility_audit(
    page: Page, site_url: str, color_scheme: str
) -> None:
    page.emulate_media(reduced_motion="reduce", color_scheme=color_scheme)
    _open_page_without_errors(page, site_url)
    results = Axe().run(page)
    assert results.violations_count == 0, results.response.get("violations", [])


def test_core_interactions(page: Page, site_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    _open_page_without_errors(page, site_url)

    menu_button = page.locator("[data-menu-button]")
    assert page.locator("[data-navigation]").evaluate(
        "element => getComputedStyle(element).visibility"
    ) == "hidden"
    menu_button.click()
    assert menu_button.get_attribute("aria-expanded") == "true"
    assert page.locator("[data-navigation]").evaluate(
        "element => element.classList.contains('is-open')"
    )
    assert page.locator("[data-navigation]").evaluate(
        "element => getComputedStyle(element).visibility"
    ) == "visible"
    assert page.locator(":focus").inner_text() == "Research"
    menu_button.click()
    assert menu_button.get_attribute("aria-expanded") == "false"

    page.locator("[data-direction='reverse']").click()
    assert page.locator("[data-hero-visual]").get_attribute("data-direction") == "reverse"
    assert "Reverse pass" in page.locator("[data-direction-caption]").inner_text()

    page.locator("[data-filter='published']").click()
    visible_categories = page.locator("[data-publication]:visible").evaluate_all(
        "items => items.map(item => item.dataset.category)"
    )
    assert visible_categories and all(
        "published" in categories.split() for categories in visible_categories
    )

    initial_theme = page.locator("html").get_attribute("data-theme") or "light"
    page.locator("[data-theme-toggle]").click()
    updated_theme = page.locator("html").get_attribute("data-theme") or "light"
    assert updated_theme != initial_theme


def test_content_is_available_without_javascript(
    browser: Browser, site_url: str
) -> None:
    context = browser.new_context(
        java_script_enabled=False,
        viewport={"width": 390, "height": 844},
    )
    page = context.new_page()
    response = page.goto(site_url, wait_until="networkidle")
    assert response is not None and response.ok
    hidden_reveals = page.locator(".reveal").evaluate_all(
        "items => items.filter(item => getComputedStyle(item).opacity === '0').length"
    )
    assert hidden_reveals == 0
    assert page.locator("[data-navigation]").evaluate(
        "element => getComputedStyle(element).visibility"
    ) == "visible"
    assert page.locator("[data-menu-button]").evaluate(
        "element => getComputedStyle(element).display"
    ) == "none"
    context.close()
