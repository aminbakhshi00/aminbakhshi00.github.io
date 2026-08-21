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
import yaml
from axe_playwright_python.sync_playwright import Axe
from bs4 import BeautifulSoup, Tag
from PIL import Image
from playwright.sync_api import Browser, Page


ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "scripts" / "build.py"
PROFILE_PATH = ROOT / "content" / "profile.yaml"
LOCAL_BROWSERS = ROOT / ".venv" / "pw-browsers"
if LOCAL_BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(LOCAL_BROWSERS))

PROFILE = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
NAV_PAGES = [page["output"] for page in PROFILE["pages"]]
ALL_PAGES = [*NAV_PAGES, "404.html"]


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
def soups(build_site: None) -> dict[str, BeautifulSoup]:
    return {
        name: BeautifulSoup((ROOT / name).read_text(encoding="utf-8"), "html.parser")
        for name in ALL_PAGES
    }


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


def _text(soup: BeautifulSoup) -> str:
    return " ".join(soup.get_text(" ", strip=True).lower().split())


def _local_path(url: str) -> Path | None:
    parsed = urlparse(url)
    if parsed.scheme or parsed.netloc or url.startswith(("#", "mailto:", "tel:")):
        return None
    path = unquote(parsed.path)
    if not path or path == "/":
        return ROOT / "index.html"
    return ROOT / path.lstrip("/")


def _document_urls(soup: BeautifulSoup) -> list[tuple[str, str]]:
    urls: list[tuple[str, str]] = []
    for tag in soup.find_all(True):
        for attribute in ("href", "src", "poster"):
            value = tag.get(attribute)
            if isinstance(value, str) and value.strip():
                urls.append((tag.name, value.strip()))
    return urls


# Content -------------------------------------------------------------------


def test_home_page_leads_with_the_person(soups: dict[str, BeautifulSoup]) -> None:
    home = soups["index.html"]
    main = home.find("main")
    assert isinstance(main, Tag)

    heading = main.find("h1")
    assert heading is not None
    assert heading.get_text(" ", strip=True) == PROFILE["site"]["name"]

    # The opening section is biographical, not a project or publication list.
    first_section = main.find("section")
    assert isinstance(first_section, Tag)
    intro = _text(BeautifulSoup(str(first_section), "html.parser"))
    assert PROFILE["site"]["affiliation"].lower() in intro
    assert PROFILE["site"]["role"].lower() in intro

    text = _text(home)
    assert PROFILE["about"]["lead"].split(".")[0].lower().lstrip() in text
    for interest in PROFILE["interests"]:
        assert interest["title"].lower() in text


def test_cv_content_is_present(soups: dict[str, BeautifulSoup]) -> None:
    text = _text(soups["cv.html"])
    for item in PROFILE["education"]:
        assert item["degree"].lower() in text
        assert item["institution"].lower() in text
    for item in PROFILE["experience"] + PROFILE["teaching"]:
        assert item["role"].lower() in text
    for item in PROFILE["honors"]:
        assert item["title"].lower() in text


def test_publications_are_listed_with_status(soups: dict[str, BeautifulSoup]) -> None:
    soup = soups["publications.html"]
    text = _text(soup)
    entries = [
        entry
        for group in PROFILE["publication_groups"]
        for entry in group["entries"]
    ]
    for entry in entries:
        assert entry["title"].lower() in text

    statuses = [
        element.get_text(" ", strip=True) for element in soup.select(".status")
    ]
    assert len(statuses) == len(entries)
    assert {entry["status"] for entry in entries} == set(statuses)


def test_research_page_covers_areas_and_projects(
    soups: dict[str, BeautifulSoup],
) -> None:
    text = _text(soups["research.html"])
    for area in PROFILE["research_areas"]:
        assert area["title"].lower() in text
    for group in PROFILE["project_groups"]:
        for project in group["projects"]:
            assert project["title"].lower() in text


# Structure -----------------------------------------------------------------


@pytest.mark.parametrize("name", ALL_PAGES)
def test_semantic_document_structure(
    soups: dict[str, BeautifulSoup], name: str
) -> None:
    soup = soups[name]
    html = soup.find("html")
    assert isinstance(html, Tag) and str(html.get("lang", "")).startswith("en")
    assert soup.find("meta", attrs={"name": "viewport"}) is not None

    description = soup.find("meta", attrs={"name": "description"})
    assert description is not None and description.get("content")

    for landmark in ("header", "nav", "main", "footer"):
        assert soup.find(landmark) is not None, f"{name}: missing <{landmark}>"

    assert len(soup.find_all("h1")) == 1, f"{name}: expected exactly one <h1>"
    levels = [int(tag.name[1]) for tag in soup.find_all(["h1", "h2", "h3", "h4"])]
    assert all(
        current <= previous + 1 for previous, current in zip(levels, levels[1:])
    ), f"{name}: heading levels skip a level"

    main = soup.find("main")
    assert isinstance(main, Tag) and main.get("id")
    skip_link = soup.find("a", href=f"#{main['id']}")
    assert skip_link is not None and "skip" in skip_link.get_text(" ", strip=True).lower()

    for image in soup.find_all("img"):
        assert image.has_attr("alt"), f"{name}: image without alt text"
        assert image.get("width") and image.get("height"), (
            f"{name}: image without intrinsic dimensions"
        )

    for button in soup.find_all("button"):
        assert button.get_text(" ", strip=True) or button.get("aria-label"), (
            f"{name}: button without an accessible name"
        )


@pytest.mark.parametrize("name", ALL_PAGES)
def test_links_are_safe_and_resolvable(
    soups: dict[str, BeautifulSoup], name: str
) -> None:
    soup = soups[name]
    ids = {str(tag["id"]) for tag in soup.find_all(id=True)}
    failures: list[str] = []

    for tag_name, url in _document_urls(soup):
        if url.startswith("#"):
            if url != "#" and unquote(url[1:]) not in ids:
                failures.append(f"{tag_name}: missing fragment target {url}")
            continue
        if urlparse(url).scheme == "http":
            failures.append(f"{tag_name}: insecure external URL {url}")
        local_path = _local_path(url)
        if local_path is not None and not local_path.is_file():
            failures.append(f"{tag_name}: missing local file {url}")

    for anchor in soup.find_all("a", target="_blank"):
        if "noopener" not in set(anchor.get("rel", [])):
            failures.append(f"a: target=_blank without rel=noopener ({anchor.get('href')})")

    assert not failures, f"{name}:\n" + "\n".join(failures)


@pytest.mark.parametrize("name", NAV_PAGES)
def test_navigation_is_consistent(soups: dict[str, BeautifulSoup], name: str) -> None:
    nav = soups[name].find("nav", attrs={"aria-label": "Primary"})
    assert isinstance(nav, Tag)

    hrefs = [anchor.get("href") for anchor in nav.find_all("a")]
    assert hrefs == NAV_PAGES, f"{name}: navigation order differs"

    current = [
        anchor.get("href")
        for anchor in nav.find_all("a")
        if anchor.get("aria-current") == "page"
    ]
    assert current == [name], f"{name}: current page not marked once"


def test_metadata_and_shared_assets(soups: dict[str, BeautifulSoup]) -> None:
    for name in ALL_PAGES:
        soup = soups[name]
        assert soup.find("link", rel=lambda value: value and "stylesheet" in value)
        assert soup.find("script", src=True)
        assert soup.find("meta", attrs={"property": "og:image"})

    for name in NAV_PAGES:
        canonical = soups[name].find("link", rel="canonical")
        assert canonical is not None
        expected = PROFILE["site"]["url"] + ("" if name == "index.html" else name)
        assert canonical.get("href") == expected

    social_card = ROOT / "assets" / "images" / "social-card.png"
    with Image.open(social_card) as image:
        assert image.size == (1200, 630)
        assert image.mode == "RGB"

    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    for name in NAV_PAGES:
        expected = PROFILE["site"]["url"] + ("" if name == "index.html" else name)
        assert f"<loc>{expected}</loc>" in sitemap
    assert (ROOT / "robots.txt").is_file()
    assert (ROOT / ".nojekyll").is_file()


def test_build_is_reproducible() -> None:
    before = {name: (ROOT / name).read_bytes() for name in ALL_PAGES}
    subprocess.run(
        [sys.executable, str(BUILD_SCRIPT)],
        cwd=ROOT,
        check=True,
        text=True,
        capture_output=True,
    )
    after = {name: (ROOT / name).read_bytes() for name in ALL_PAGES}
    assert before == after


# Browser -------------------------------------------------------------------


def _open_page_without_errors(page: Page, url: str) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on(
        "console",
        lambda message: console_errors.append(message.text)
        if message.type == "error"
        else None,
    )
    page.on("pageerror", lambda error: page_errors.append(str(error)))

    response = page.goto(url, wait_until="networkidle")
    assert response is not None and response.ok
    assert not console_errors, f"Console errors: {console_errors}"
    assert not page_errors, f"Page errors: {page_errors}"


@pytest.mark.parametrize("name", ALL_PAGES)
@pytest.mark.parametrize(("width", "height"), ((320, 568), (768, 1024), (1440, 900)))
def test_responsive_layout_has_no_horizontal_overflow(
    page: Page, site_url: str, name: str, width: int, height: int
) -> None:
    page.set_viewport_size({"width": width, "height": height})
    _open_page_without_errors(page, f"{site_url}/{name}")
    overflow = page.evaluate(
        "document.documentElement.scrollWidth - document.documentElement.clientWidth"
    )
    assert overflow <= 1, f"{name} overflows by {overflow}px at {width}x{height}"


@pytest.mark.parametrize("name", ALL_PAGES)
@pytest.mark.parametrize("color_scheme", ("light", "dark"))
def test_automated_accessibility_audit(
    page: Page, site_url: str, name: str, color_scheme: str
) -> None:
    page.emulate_media(reduced_motion="reduce", color_scheme=color_scheme)
    _open_page_without_errors(page, f"{site_url}/{name}")
    results = Axe().run(page)
    assert results.violations_count == 0, results.response.get("violations", [])


def test_mobile_menu_and_theme_toggle(page: Page, site_url: str) -> None:
    page.set_viewport_size({"width": 390, "height": 844})
    _open_page_without_errors(page, f"{site_url}/index.html")

    navigation = page.locator("[data-navigation]")
    menu_button = page.locator("[data-menu-button]")
    assert navigation.evaluate("element => getComputedStyle(element).visibility") == "hidden"

    menu_button.click()
    assert menu_button.get_attribute("aria-expanded") == "true"
    assert navigation.evaluate("element => getComputedStyle(element).visibility") == "visible"
    assert page.locator(":focus").inner_text() == PROFILE["pages"][0]["nav"]

    page.keyboard.press("Escape")
    assert menu_button.get_attribute("aria-expanded") == "false"

    theme_button = page.locator("[data-theme-toggle]")
    before = page.locator("html").get_attribute("data-theme") or "light"
    theme_button.click()
    after = page.locator("html").get_attribute("data-theme") or "light"
    assert after != before
    # The label always names the theme the button would switch to next.
    assert before in (theme_button.get_attribute("aria-label") or "")

    # The choice survives a page change.
    menu_button.click()
    page.locator("[data-navigation] a", has_text="Research").click()
    page.wait_for_load_state("networkidle")
    assert page.locator("html").get_attribute("data-theme") == after


def test_navigation_moves_between_pages(page: Page, site_url: str) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/index.html")
    for item in PROFILE["pages"][1:]:
        page.locator("[data-navigation] a", has_text=item["nav"]).first.click()
        page.wait_for_load_state("networkidle")
        assert page.url.endswith(item["output"])
        assert page.locator("main h1").inner_text() == item["heading"]


@pytest.mark.parametrize("name", ALL_PAGES)
def test_content_is_available_without_javascript(
    browser: Browser, site_url: str, name: str
) -> None:
    context = browser.new_context(
        java_script_enabled=False,
        viewport={"width": 390, "height": 844},
    )
    page = context.new_page()
    response = page.goto(f"{site_url}/{name}", wait_until="networkidle")
    assert response is not None and response.ok
    assert page.locator("[data-navigation]").evaluate(
        "element => getComputedStyle(element).visibility"
    ) == "visible"
    assert page.locator("[data-menu-button]").evaluate(
        "element => getComputedStyle(element).display"
    ) == "none"
    assert page.locator("main").inner_text().strip()
    context.close()
