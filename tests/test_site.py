"""Structural, asset, accessibility, and responsive checks for the site."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest
import yaml
from axe_playwright_python.sync_playwright import Axe
from bs4 import BeautifulSoup, Tag
from PIL import Image
from playwright.sync_api import Browser, Page, Route, expect


ROOT = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = ROOT / "scripts" / "build.py"
PROFILE_PATH = ROOT / "content" / "profile.yaml"
LOCAL_BROWSERS = ROOT / ".venv" / "pw-browsers"
if LOCAL_BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(LOCAL_BROWSERS))

PROFILE = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
NAV_PAGES = [page["output"] for page in PROFILE["pages"]]
WORK_PAGES = [page["output"] for page in PROFILE["works"]]
LISTED_PAGES = [*NAV_PAGES, *WORK_PAGES]  # those that search engines should show
ALL_PAGES = [*LISTED_PAGES, "404.html"]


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
    if path in ("", "/", "./"):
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


def test_home_page_is_a_short_portfolio(soups: dict[str, BeautifulSoup]) -> None:
    """The person first, then the three works in order, in few words."""

    main = soups["index.html"].find("main")
    assert isinstance(main, Tag)
    heading = main.find("h1")
    assert heading is not None
    assert heading.get_text(" ", strip=True) == PROFILE["site"]["name"]

    hello = _text(BeautifulSoup(str(main.find("section")), "html.parser"))
    assert PROFILE["site"]["affiliation"].lower() in hello
    assert PROFILE["site"]["role"].lower() in hello

    doors = [str(door["href"]) for door in main.select("[data-door]")]
    assert doors == [f"#{door['id']}" for door in PROFILE["hello"]["doors"]]
    ids = [str(tag["id"]) for tag in main.find_all(id=True)]
    assert [f"#{name}" for name in ids if f"#{name}" in doors] == doors

    text = BeautifulSoup(str(main), "html.parser")
    assert PROFILE["about"]["lead"].lower() in _text(text)
    for drawing in text.find_all("svg"):  # labels, of which one of two layouts is shown
        drawing.decompose()
    assert len(_text(text).split()) < 780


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


def test_research_page_covers_every_project(soups: dict[str, BeautifulSoup]) -> None:
    text = _text(soups["research.html"])
    for group in PROFILE["project_groups"]:
        for project in group["projects"]:
            assert project["title"].lower() in text


def test_projects_are_ranked_the_same_everywhere(
    soups: dict[str, BeautifulSoup],
) -> None:
    """ReLU NARX networks first, reversible integration second, composites third."""

    ranks = {
        "index.html": ("a network that listens", "simulations that run backward improving", "composite damage,"),
        "research.html": ("relu narx networks on", "remat: bit-reversible", "surrogate models for"),
        "cv.html": ("relu narx networks on", "remat: bit-reversible", "surrogate models for"),
    }
    for name, phrases in ranks.items():
        main = soups[name].find("main")
        text = _text(BeautifulSoup(str(main), "html.parser"))
        places = [text.find(phrase) for phrase in phrases]
        assert -1 not in places and places == sorted(places), f"{name}: {places}"

    # On the CV the projects come before everything else.
    sections = [heading.get_text(strip=True) for heading in soups["cv.html"].select("main h2")]
    assert sections[0] == "Research projects"
    assert len(soups["cv.html"].select(".entry-lead")) == 3

    for name in ALL_PAGES:
        assert "**" not in soups[name].get_text(), f"{name}: unrendered bold marks"


def test_numbers_on_the_page_match_the_networks(soups: dict[str, BeautifulSoup]) -> None:
    text = _text(soups["index.html"])
    tune = json.loads((ROOT / "assets/data/tune.json").read_text(encoding="utf-8"))
    for network in ("many", "written"):
        assert f"{len(tune[network]['weights']):,} weights" in text
    assert f"{8**7:,} tunes" in text


def test_nothing_is_underlined() -> None:
    css = (ROOT / "assets/css/styles.css").read_text(encoding="utf-8")
    assert "underline" not in css
    assert not re.search(r"border-(left|bottom|top)\s*:", css)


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
    assert hrefs == ["./", *NAV_PAGES[1:]], f"{name}: navigation order differs"

    current = [
        anchor.get("href")
        for anchor in nav.find_all("a")
        if anchor.get("aria-current") == "page"
    ]
    expected = "./" if name == "index.html" else name
    assert current == [expected], f"{name}: current page not marked once"


def test_metadata_and_shared_assets(soups: dict[str, BeautifulSoup]) -> None:
    for name in ALL_PAGES:
        soup = soups[name]
        assert soup.find("link", rel=lambda value: value and "stylesheet" in value)
        assert soup.find("script", src=True)
        assert soup.find("meta", attrs={"property": "og:image"})

    for name in LISTED_PAGES:
        canonical = soups[name].find("link", rel="canonical")
        assert canonical is not None
        expected = PROFILE["site"]["url"] + ("" if name == "index.html" else name)
        assert canonical.get("href") == expected

    social_card = ROOT / "assets" / "images" / "social-card.png"
    with Image.open(social_card) as image:
        assert image.size == (1200, 630)
        assert image.mode == "RGB"

    sitemap = (ROOT / "sitemap.xml").read_text(encoding="utf-8")
    for name in LISTED_PAGES:
        expected = PROFILE["site"]["url"] + ("" if name == "index.html" else name)
        assert f"<loc>{expected}</loc>" in sitemap
    assert "404" not in sitemap
    assert (ROOT / "robots.txt").is_file()
    assert (ROOT / ".nojekyll").is_file()


def test_search_results_are_distinct(soups: dict[str, BeautifulSoup]) -> None:
    """Every page has its own title and a description that is not cut off."""

    titles = [soups[name].title.get_text() for name in LISTED_PAGES]
    descriptions = [
        str(soups[name].find("meta", attrs={"name": "description"})["content"])
        for name in LISTED_PAGES
    ]
    assert len(set(titles)) == len(set(descriptions)) == len(LISTED_PAGES)
    assert all(PROFILE["site"]["name"] in title for title in titles)
    assert all(50 <= len(text) <= 165 for text in descriptions)

    for name in ALL_PAGES:
        robots = soups[name].find("meta", attrs={"name": "robots"})
        assert (robots is not None) == (name == "404.html"), name


def test_home_page_has_one_address(soups: dict[str, BeautifulSoup]) -> None:
    for name in ALL_PAGES:
        for _, url in _document_urls(soups[name]):
            assert "index.html" not in url, f"{name}: {url}"


def test_structured_data(soups: dict[str, BeautifulSoup]) -> None:
    site = PROFILE["site"]
    for name in LISTED_PAGES:
        script = soups[name].find("script", type="application/ld+json")
        assert script is not None, name
        graph = json.loads(script.string)["@graph"]
        kinds = [node["@type"] for node in graph]
        assert graph[0]["url"] == soups[name].find("link", rel="canonical")["href"]
        assert kinds[0] == ("ProfilePage" if name == "index.html" else "WebPage")

        person = next(node for node in graph if node["@type"] == "Person")
        assert person["name"] == site["name"]
        assert any("orcid.org" in url for url in person["sameAs"])
        assert _local_path(person["image"].removeprefix(site["url"])).is_file()

        # Every reference leads to something on the same page.
        known = {node["@id"] for node in graph if "@id" in node}
        for node in graph:
            for value in node.values():
                if isinstance(value, dict) and set(value) == {"@id"}:
                    assert value["@id"] in known, f"{name}: {value}"

        # Only papers that are out, by the person and the others.
        text = _text(soups[name])
        for paper in (node for node in graph if node["@type"] == "ScholarlyArticle"):
            assert paper["headline"].lower() in text
            assert len(paper["author"]) == 2
            assert paper["author"][0]["@id"] == person["@id"]
        assert ("BreadcrumbList" in kinds) == (name in WORK_PAGES)
    out = [e for g in PROFILE["publication_groups"] for e in g["entries"] if e.get("published_on")]
    assert out and all(entry["status_kind"] == "published" for entry in out)


def test_each_work_has_a_page(soups: dict[str, BeautifulSoup]) -> None:
    worlds = [door["id"] for door in PROFILE["hello"]["doors"]]
    assert [work["world"] for work in PROFILE["works"]] == worlds
    for work in PROFILE["works"]:
        main = soups[work["output"]].find("main")
        assert len(main.get_text(" ", strip=True).split()) > 200
        for paper in main.select(".paper"):
            assert f"paper-{work['world']}" in paper["class"]
        for name in ("index.html", "research.html"):
            assert soups[name].find("main").find("a", href=work["output"]), name


def test_sitemap_dates_move_only_with_the_text(tmp_path: Path) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import build

    path = tmp_path / "sitemap.xml"
    build.render_sitemap(PROFILE, set(), path)
    path.write_text(re.sub(r"<lastmod>.+?<", "<lastmod>2020-01-01<", path.read_text()))
    build.render_sitemap(PROFILE, {"cv.html"}, path)
    dates = dict(re.findall(r"<loc>(.+?)</loc>\s*<lastmod>(.+?)</lastmod>", path.read_text()))
    moved = {url for url, day in dates.items() if day != "2020-01-01"}
    assert moved == {PROFILE["site"]["url"] + "cv.html"}
    assert build._wording("a.css?v=0123456789") == build._wording("a.css?v=abcdef0123")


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
@pytest.mark.parametrize(("width", "height"), ((320, 568), (768, 1024), (1024, 768), (1440, 900)))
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
    expect(navigation).to_be_hidden()

    menu_button.click()
    assert menu_button.get_attribute("aria-expanded") == "true"
    expect(navigation).to_be_visible()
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


REVERSIBILITY = """
async () => {
  const { WaveField, UNIT, floatRoundTrip } = await import("/assets/js/field.js");
  const [cols, rows] = [120, 70];
  const blocked = new Uint8Array(cols * rows);
  for (let i = 0; i < blocked.length; i += 1) {
    if (Math.hypot((i % cols) - 80, Math.floor(i / cols) - 35) < 9) blocked[i] = 1;
  }
  const field = new WaveField(cols, rows, { blocked, freeEdges: true });
  const initial = Int32Array.from(blocked, (_, i) => (i % cols > 20 && i % cols < 34 ? UNIT : 0));
  field.load(initial);
  field.seek(700);
  const moved = field.mismatches();
  // Inputs added along the way, including past the edge and after a partial reversal.
  field.push(10, 10, 3, UNIT);
  field.push(119, 0, 4, -UNIT);
  field.seek(900);
  field.seek(300);
  field.push(60, 35, 3, UNIT);
  field.seek(1100);
  field.seek(0);
  const trip = floatRoundTrip(field, 700);
  let slice = trip.next();
  while (!slice.done) slice = trip.next();
  return {
    moved,
    left: field.mismatches(),
    inputs: field.inputs.length,
    float: slice.value.mismatches,
  };
}
"""


def test_wave_field_reverses_exactly(page: Page, site_url: str) -> None:
    """The claim made on the home page: every integer comes back."""

    page.goto(f"{site_url}/404.html")
    result = page.evaluate(REVERSIBILITY)
    assert result["moved"] > 1000
    assert result["left"] == 0
    assert result["inputs"] == 0
    assert result["float"] > 1000


def _set_slider(page: Page, selector: str, value: int) -> None:
    page.locator(selector).evaluate(
        """(slider, value) => {
          slider.value = value;
          slider.dispatchEvent(new Event("input", { bubbles: true }));
        }""",
        value,
    )


def _scroll(page: Page, selector: str, part: float, wait: int = 1300) -> None:
    """Scroll through a pinned part; `part` runs from 0 to 1."""

    page.evaluate(
        """([selector, part]) => {
          const box = document.querySelector(selector).getBoundingClientRect();
          const top = scrollY + box.top + part * Math.max(0, box.height - innerHeight);
          scrollTo({ top, behavior: "instant" });
        }""",
        [selector, part],
    )
    page.wait_for_timeout(wait)


def _open_home(page: Page, site_url: str, width: int = 1440, height: int = 900) -> None:
    page.set_viewport_size({"width": width, "height": height})
    _open_page_without_errors(page, f"{site_url}/index.html")
    page.wait_for_function("window.works?.cell")


@pytest.mark.parametrize("motion", ("reduce", "no-preference"))
@pytest.mark.parametrize("width", (360, 820, 1440))
def test_title_lines_are_equally_wide(
    page: Page, site_url: str, width: int, motion: str
) -> None:
    page.emulate_media(reduced_motion=motion)
    page.add_init_script(
        """window.moved = 0;
        new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) moved += entry.value;
        }).observe({ type: "layout-shift", buffered: true });"""
    )
    _open_home(page, site_url, width)
    page.wait_for_timeout(1500)
    assert page.evaluate("moved") < 0.1  # the opening animation pushes nothing aside
    widths = page.evaluate(
        """() => [...document.querySelectorAll(".lockup")].map((title) =>
          [...title.querySelectorAll(".lockup-line")].map((line) => {
            const range = document.createRange();
            range.selectNodeContents(line);
            return range.getBoundingClientRect().width;
          }))"""
    )
    assert len(widths) == 4
    for first, second in widths:
        assert abs(first - second) < 0.02 * first, widths


@pytest.mark.parametrize("name", ("index.html", "research.html"))
def test_styles_and_scripts_are_never_stale(page: Page, site_url: str, name: str) -> None:
    """Every address changes with its file, so a browser cannot mix an old and a new version."""

    seen = {}
    page.on("request", lambda request: seen.setdefault(urlparse(request.url).path[1:], request.url))
    page.goto(f"{site_url}/{name}", wait_until="networkidle")
    files = {path for path in seen if path.endswith((".css", ".js"))}
    assert {"assets/css/styles.css", "assets/js/main.js", "assets/js/field.js"} <= files
    for path in files:
        code = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()[:10]
        assert urlparse(seen[path]).query == f"v={code}", path


def test_scrolling_opens_the_first_door(page: Page, site_url: str) -> None:
    # Scripts arrive late on a real connection; the sequence must still work.
    def deliver_late(route: Route) -> None:
        time.sleep(0.5)
        route.continue_()

    page.route("**/assets/js/home.js*", deliver_late)
    _open_home(page, site_url)
    door = page.locator("[data-door='narx']")
    cover = page.locator("#narx")
    expect(cover).to_have_css("opacity", "0")
    assert door.bounding_box()["width"] < 500

    _scroll(page, "[data-opening]", 1)
    assert page.evaluate("works.opening.state.open") == 1
    assert door.bounding_box()["width"] == 1440
    expect(cover).to_have_css("opacity", "1")
    for label in page.locator("[data-loop-label]").all():
        expect(label).to_be_in_viewport()

    # And back again, then through the door by its link.
    _scroll(page, "[data-opening]", 0)
    expect(cover).to_have_css("opacity", "0")
    page.wait_for_function("document.querySelector('[data-door]').offsetWidth < 600")
    door.click(position={"x": 60, "y": 40})
    page.wait_for_function("works.opening.state.open === 1", timeout=8_000)
    expect(cover).to_have_css("opacity", "1")
    assert page.url.endswith("#narx")


@pytest.mark.parametrize(
    ("width", "height"), ((375, 553), (844, 390), (1024, 768), (1366, 660), (1920, 1080))
)
def test_doors_keep_their_words_clear(
    page: Page, site_url: str, width: int, height: int
) -> None:
    """The line drawn in each door stays below its text."""

    page.emulate_media(reduced_motion="reduce")
    _open_home(page, site_url, width, height)
    page.wait_for_timeout(300)
    touched = page.evaluate(
        """() => {
          const canvas = document.querySelector("[data-doors-line]");
          const frame = canvas.getBoundingClientRect();
          const ratio = canvas.width / frame.width;
          const context = canvas.getContext("2d");
          return [...document.querySelectorAll(".door-text > span")].filter((words) => {
            const range = document.createRange();
            range.selectNodeContents(words);
            const box = range.getBoundingClientRect();
            const { data } = context.getImageData(
              (box.left - frame.left) * ratio, (box.top - frame.top) * ratio,
              box.width * ratio, box.height * ratio,
            );
            return data.some((value, i) => i % 4 === 3 && value > 0);
          }).map((words) => words.textContent);
        }"""
    )
    assert touched == []


PARTS = ("delay", "loop", "press", "both", "was")


def test_light_switch_network(page: Page, site_url: str) -> None:
    """Three neurons are a light switch, and every part has the job the page gives it."""

    page.goto(f"{site_url}/404.html")
    for name in ("gsap", "ScrollTrigger"):
        page.add_script_tag(url=f"{site_url}/assets/js/vendor/{name}.min.js")
    result = page.evaluate(
        """async (parts) => {
          const { NET, step } = await import("/assets/js/switch.js");
          const run = (presses, out = null) => {
            let state = { now: 0, a2: 0 };
            return presses.map((now) => {
              state = step({ now, before: state.now, last: state.a2 }, out);
              return state.a2;
            });
          };
          // Every way to work the button for twelve steps.
          let wrong = 0;
          for (let code = 0; code < 4096; code += 1) {
            const presses = Array.from({ length: 12 }, (_, i) => (code >> i) & 1);
            let light = 0;
            const want = presses.map((now, i) => (light ^= now && !presses[i - 1] ? 1 : 0));
            if (String(run(presses)) !== String(want)) wrong += 1;
          }
          const tap = [1, 0, 0, 1, 0, 0];
          const hold = [1, 1, 1, 1, 1, 1];
          return {
            wrong, net: NET,
            tap: Object.fromEntries(parts.map((part) => [part, run(tap, part)])),
            hold: Object.fromEntries(parts.map((part) => [part, run(hold, part)])),
          };
        }""",
        list(PARTS),
    )
    assert result["wrong"] == 0
    assert result["hold"]["delay"] == [1, 0, 1, 0, 1, 0]  # one long press looks like many
    assert result["tap"]["loop"] == result["tap"]["was"] == [1, 0, 0, 1, 0, 0]  # forgets
    assert result["tap"]["press"] == [0] * 6  # never sees the button
    assert min(result["tap"]["both"]) == 1  # cannot go off

    # The numbers in the drawing are the weights that run.
    net, neurons = result["net"], ("press", "both", "was")
    want = {}
    for i, neuron in enumerate(neurons):
        for source, weights in (("now", net["IW11"][0]), ("before", net["IW11"][1]), ("last", net["LW12"][0])):
            want[f"{source}-{neuron}"] = weights[i]
        want[f"{neuron}-lamp"] = net["LW21"][i]
    want = {line: weight for line, weight in want.items() if weight}
    page.goto(f"{site_url}/index.html")
    for drawing in page.locator("[data-net]").all():
        drawn = drawing.evaluate(
            """(net) => Object.fromEntries([...net.querySelectorAll("[data-line]")].map((line) =>
              [line.dataset.line, Number(line.querySelector(".net-weight").textContent.replace("−", "-"))]))"""
        )
        assert drawn == want
        assert drawing.locator(".net-bias .net-weight").text_content() == "−1"
    assert net["b1"] == [0, -1, 0] and net["b2"] == 0


@pytest.mark.parametrize("width", (390, 1440))
def test_light_switch_in_the_page(page: Page, site_url: str, width: int) -> None:
    page.emulate_media(reduced_motion="reduce")  # so that it does not press itself
    _open_home(page, site_url, width)
    _scroll(page, "[data-switch]", 0, 300)
    button = page.locator("[data-switch-button]")
    status = page.locator("[data-switch-status]")
    section = page.locator("[data-switch]")
    part = lambda name: page.locator(f"[data-net]:visible [data-part='{name}']")  # noqa: E731
    lit = re.compile(r"\bis-lit\b")
    expect(status).to_have_text("Off. Press the button.")

    # By pointer, then by keyboard, and by a bare click as a screen reader sends it.
    button.click()
    expect(section).to_have_class(lit)
    expect(status).to_contain_text("On.")
    results = Axe().run(page, "[data-switch]")
    assert results.violations_count == 0, results.response.get("violations", [])
    button.press("Enter")
    expect(section).not_to_have_class(lit)
    button.evaluate("(element) => element.click()")
    expect(section).to_have_class(lit)

    # Holding the button is one press, until the input delay is taken out.
    def key(name: str) -> None:
        button.evaluate(
            "(element, name) => element.dispatchEvent(new KeyboardEvent(name, { key: ' ' }))", name
        )

    key("keydown")
    expect(section).not_to_have_class(lit)
    page.wait_for_timeout(2200)
    expect(section).not_to_have_class(lit)
    key("keyup")
    part("delay").press("Enter")
    expect(part("delay")).to_have_attribute("aria-pressed", "true")
    expect(status).to_contain_text("one long press looks like many")
    key("keydown")
    for _ in range(2):
        expect(section).to_have_class(lit)
        expect(section).not_to_have_class(lit)
    key("keyup")
    page.locator("[data-switch-back]").click()
    expect(part("delay")).to_have_attribute("aria-pressed", "false")

    # Without the loop the light goes out by itself.
    part("loop").focus()
    page.keyboard.press("Enter")
    expect(status).to_contain_text("it forgets the light at once")
    button.click()
    expect(section).to_have_class(lit)
    expect(section).not_to_have_class(lit)

    symbols = page.locator("[data-switch-symbols]")
    equation = page.locator(".switch-equation")
    expect(equation).to_be_hidden()
    symbols.click()
    expect(equation).to_be_visible()
    expect(symbols).to_have_attribute("aria-pressed", "true")


def test_light_never_flashes_quickly(page: Page, site_url: str) -> None:
    """Fast clicking must stay below three flashes a second."""

    page.emulate_media(reduced_motion="reduce")
    _open_home(page, site_url)
    _scroll(page, "[data-switch]", 0, 300)
    changes = page.evaluate(
        """() => new Promise((resolve) => {
          const section = document.querySelector("[data-switch]");
          const button = document.querySelector("[data-switch-button]");
          let changes = 0;
          let lit = section.classList.contains("is-lit");
          new MutationObserver(() => {
            const now = section.classList.contains("is-lit");
            if (now !== lit) changes += 1;
            lit = now;
          }).observe(section, { attributes: true, attributeFilter: ["class"] });
          const clicks = setInterval(() => button.click(), 60);
          setTimeout(() => { clearInterval(clicks); resolve(changes); }, 3000);
        })"""
    )
    assert 2 <= changes <= 3 * 2 * 3


def test_network_labels_fit(page: Page, site_url: str) -> None:
    """Words, symbols and weights stay inside their shapes, in both layouts."""

    page.emulate_media(reduced_motion="reduce")
    for width in (360, 1440):
        _open_home(page, site_url, width)
        page.wait_for_timeout(300)
        for _ in range(2):
            wide = page.evaluate(
                """() => [...document.querySelectorAll("[data-value]")]
                  .filter((node) => node.getClientRects().length && node.closest("svg").clientWidth)
                  .flatMap((node) => {
                    const shape = node.querySelector(".net-shape").getBBox();
                    return [...node.querySelectorAll(":scope > text")]
                      .filter((text) => text.getClientRects().length && text.textContent.trim())
                      .filter((text) => text.getBBox().width > shape.width * 0.9)
                      .map((text) => text.textContent);
                  })"""
            )
            assert wide == []
            page.locator("[data-switch-symbols]").click()


def _step_at(page: Page, part: float) -> None:
    _scroll(page, "[data-undo]", part)


def test_undo_sequence_returns_to_its_start(page: Page, site_url: str) -> None:
    _open_home(page, site_url)
    stored = lambda name: page.locator(f"[data-stack='{name}'] [data-stack-count]")  # noqa: E731

    _step_at(page, 0.45)
    page.wait_for_function("works.undo.field.step === 560", timeout=10_000)
    assert page.evaluate("works.undo.field.mismatches()") > 10_000
    expect(stored("all")).to_have_text("560")

    _step_at(page, 1)
    page.wait_for_function("works.undo.field.step === 0", timeout=10_000)
    assert page.evaluate("works.undo.field.mismatches()") == 0
    # Storage is counted for the whole run, not for where the replay stands.
    expect(stored("all")).to_have_text("560")
    expect(stored("some")).to_have_text("31")
    expect(stored("ours")).to_have_text("2")

    proof = page.locator("[data-undo-step='exact'] p")
    expect(proof).to_contain_text(re.compile(r": 0 of [\d,]+ numbers changed"), timeout=15_000)
    assert page.evaluate("works.undo.proof.float") > 10_000


def test_checkpoint_count_is_the_smallest_that_works(page: Page, site_url: str) -> None:
    """Dynamic programming over schedules that compute no step more than twice."""

    page.goto(f"{site_url}/404.html")
    page.add_script_tag(url=f"{site_url}/assets/js/vendor/gsap.min.js")
    page.add_script_tag(url=f"{site_url}/assets/js/vendor/ScrollTrigger.min.js")
    counts = page.evaluate(
        """async () => {
          const { checkpoints } = await import("/assets/js/undo.js");
          return Array.from({ length: 560 }, (_, i) => checkpoints(i + 1));
        }"""
    )
    # With s states kept and at most r passes, (s + r)! / (s! r!) steps can be reversed.
    for steps, kept in enumerate(counts, start=1):
        reach = lambda s: (s + 3) * (s + 2) // 2  # noqa: E731
        assert reach(kept) >= steps and (kept == 0 or reach(kept - 1) < steps)


@pytest.mark.parametrize(
    ("width", "height"), ((375, 553), (844, 390), (1024, 768), (1366, 660), (1920, 1080))
)
def test_pinned_text_is_readable(
    page: Page, site_url: str, width: int, height: int
) -> None:
    """Each caption is on screen, clear of the header and of the stacks."""

    _open_home(page, site_url, width, height)
    check = """(selector) => {
      const node = document.querySelector(selector);
      const range = document.createRange();
      range.selectNodeContents(node);
      const box = range.getBoundingClientRect();
      const bar = document.querySelector(".dock").getBoundingClientRect();
      const problems = [];
      if (getComputedStyle(node).visibility !== "visible") problems.push("hidden");
      if (Number(getComputedStyle(node).opacity) < 0.99) problems.push("faint");
      if (box.top < bar.bottom || box.bottom > innerHeight) problems.push("outside");
      if (box.left < 0 || box.right > innerWidth) problems.push("cut");
      for (const stack of document.querySelectorAll("[data-stack]")) {
        const other = stack.getBoundingClientRect();
        if (box.left < other.right && other.left < box.right && box.top < other.bottom && other.top < box.bottom)
          problems.push("covered");
      }
      return problems;
    }"""
    found = {}
    for step, part in (("forward", 0.2), ("store", 0.45), ("undo", 0.7), ("exact", 0.97)):
        _scroll(page, "[data-undo]", part, 1100)
        found[step] = page.evaluate(check, f"[data-undo-step='{step}']")
    for index, part in ((1, 0.15), (2, 0.55), (3, 0.92)):
        _scroll(page, "[data-zoom]", part, 1100)
        found[index] = page.evaluate(check, f".zoom-names li:nth-child({index})")
    assert not any(found.values()), found


@pytest.mark.parametrize("width", (390, 1440))
def test_moving_page_stays_accessible(page: Page, site_url: str, width: int) -> None:
    """Text that waits for its scroll position is still there for a screen reader."""

    _open_home(page, site_url, width)
    for part in (("[data-opening]", 1), ("[data-undo]", 0.7), ("[data-zoom]", 0.5)):
        _scroll(page, *part)
        results = Axe().run(page)
        assert results.violations_count == 0, results.response.get("violations", [])
        for level in (1, 2, 3):
            spoken = page.get_by_role("heading", level=level).count()
            assert spoken == page.locator(f"main h{level}").count(), (part, level)


@pytest.mark.parametrize("name", ("index.html", "cv.html"))
def test_print_shows_the_text(page: Page, site_url: str, name: str) -> None:
    page.set_viewport_size({"width": 720, "height": 960})
    _open_page_without_errors(page, f"{site_url}/{name}")
    page.emulate_media(media="print")
    for heading in page.locator("main :is(h1, h2, h3)").all():
        expect(heading).to_be_visible()
        expect(heading).to_have_css("opacity", "1")
    if name == "cv.html":
        expect(page.locator(".brand")).to_be_visible()


def test_fiber_breaks_under_load(page: Page, site_url: str) -> None:
    _open_home(page, site_url)
    _scroll(page, "[data-cell]", 0, 200)
    number = page.locator("[data-cell-stiffness]")
    # It is pulled once when it arrives.
    expect(number).to_have_text(re.compile(r"^\d%$|^1\d%$"), timeout=10_000)

    left = []
    for value in range(0, 61, 6):
        _set_slider(page, "[data-cell-slider]", value)
        left.append(int(number.inner_text().rstrip("%")))
    assert left[0] == 100 and left == sorted(left, reverse=True) and left[-1] < 20
    hurt = page.evaluate(
        "(() => { const { damage, kind } = works.cell.state; return [Math.max(...damage), damage.some((d, i) => d && kind[i])]; })()"
    )
    assert hurt[0] > 0.9 and hurt[1] is False  # the matrix breaks, not the fiber

    before = page.evaluate("[...works.cell.state.kind]")
    page.locator("[data-cell-new]").click()
    page.wait_for_function(
        "(before) => works.cell.state.kind.some((kind, i) => kind !== before[i])", arg=before
    )


def test_reduced_motion_keeps_everything_still(page: Page, site_url: str) -> None:
    page.emulate_media(reduced_motion="reduce")
    _open_home(page, site_url)
    expect(page.locator("html")).not_to_have_class(re.compile(r"\bsim\b"))
    expect(page.locator("#narx h2")).to_be_visible()
    for step in page.locator("[data-undo-step]").all():
        expect(step).to_be_visible()
    _scroll(page, "[data-inside]", 0, 300)
    expect(page.locator("[data-box='written']")).to_be_visible()
    _scroll(page, "[data-compare]", 0, 300)
    expect(page.locator("[data-waits]")).to_be_visible(timeout=15_000)

    pictures = """() => [...document.querySelectorAll("canvas")]
      .filter((canvas) => canvas.width && canvas.getContext("2d"))
      .map((canvas) => canvas.toDataURL())"""
    before = page.evaluate(pictures)
    page.wait_for_timeout(900)
    assert len(before) > 10 and page.evaluate(pictures) == before
    # Nothing plays unless asked.
    expect(page.locator("[data-box='fixed'] [data-box-play]")).to_have_text("Play")


@pytest.mark.parametrize("blocked", ("vendor/gsap.min.js", "home.js", "box.js"))
def test_home_page_recovers_when_a_script_is_missing(
    page: Page, site_url: str, blocked: str
) -> None:
    page.route(f"**/{blocked}*", lambda route: route.abort())
    page.goto(f"{site_url}/index.html")
    expect(page.locator("html")).not_to_have_class(re.compile(r"\bsim\b"), timeout=8_000)
    for selector in ("#narx h2", "[data-undo-step='exact'] h3", "#layers .closing-text"):
        expect(page.locator(selector)).to_be_visible()
    for selector in ("[data-switch-button]", "[data-switch-task]", "[data-box='fixed']", "[data-cell-load]", ".zoom", ".doors-line"):
        expect(page.locator(selector)).to_be_hidden()


def test_text_remains_when_the_networks_are_missing(page: Page, site_url: str) -> None:
    page.route("**/tune.json", lambda route: route.abort())
    page.goto(f"{site_url}/index.html")
    page.wait_for_function("window.works?.cell")
    expect(page.locator("[data-switch-button]")).to_be_visible()
    for part, heading in zip((".switch", ".inside", ".written"), page.locator(".chapter h3").all()):
        _scroll(page, part, 0, 300)
        expect(heading).to_be_visible()
    expect(page.locator("[data-box='fixed']")).to_be_hidden()


def test_dots_keep_their_colors_without_webgl(page: Page, site_url: str) -> None:
    page.goto(f"{site_url}/404.html")
    pixels = page.evaluate(
        """async () => {
          const real = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
            return type === "webgl" ? null : real.call(this, type, ...rest);
          };
          const { DotRenderer } = await import("/assets/js/field.js");
          const canvas = document.createElement("canvas");
          const dots = new DotRenderer(canvas, 2, 1);
          dots.resize(16, 8);
          dots.draw([1, -1], 1, {
            crest: [10, 20, 30], trough: [200, 100, 50], lattice: [0, 0, 0],
          });
          const read = (x) => [...canvas.getContext("2d").getImageData(x, 4, 1, 1).data];
          return [read(4), read(12)];
        }"""
    )
    assert pixels == [[10, 20, 30, 255], [200, 100, 50, 255]]


MELODY_NETWORKS = """
async () => {
  const { Narx, stream, usualScores } = await import("/assets/js/narx.js");
  const data = await (await fetch("/assets/data/tune.json")).json();
  let seed = 7;
  const note = () => ((seed = (seed * 16807) % 2147483647) >> 8) % 8;
  const tunes = Array.from({ length: 150 }, () => Array.from({ length: 7 }, note));
  const report = {};
  for (const id of ["fixed", "many"]) {
    const network = new Narx(data[id]);
    report[id] = { size: network.size, taps: data[id].taps, waits: data[id].waits, at: {} };
    for (let wait = 4; wait <= 40; wait += 1) {
      let right = 0;
      const starts = {};
      for (const tune of tunes) {
        const { said } = network.run(stream(tune, wait, 54));
        right += tune.filter((value, i) => said[7 + wait + i] === value).length;
        const start = said.findIndex((symbol) => symbol < 8) + 1;
        starts[start] = (starts[start] ?? 0) + 1;
      }
      const start = Object.keys(starts).reduce((a, b) => (starts[a] >= starts[b] ? a : b));
      report[id].at[wait] = { right: right / 1050, start: Number(start), share: starts[start] / 150 };
    }
    // What is held of a tune during a long silence.
    const usual = usualScores(network, 40, 54, 7);
    let [echoes, steady, pairs] = [0, 0, 0];
    for (const tune of tunes) {
      const { scores } = network.run(stream(tune, 40, 54));
      const held = (t) => Array.from({ length: 8 }, (_, k) => scores[t * 10 + k] - usual[t * 10 + k]);
      tune.forEach((value, i) => {
        const now = held(13 + i);
        echoes += now.indexOf(Math.max(...now)) === value;
      });
      const dot = (a, b) => a.reduce((sum, value, k) => sum + value * b[k], 0);
      for (let t = 19; t < 30; t += 1) {
        const [a, b] = [held(t), held(t + 1)];
        steady += dot(a, b) / Math.sqrt(dot(a, a) * dot(b, b));
        pairs += 1;
      }
    }
    Object.assign(report[id], { echo: echoes / 1050, steady: steady / pairs });
  }
  return report;
}
"""


def test_trained_networks_do_what_the_page_says(page: Page, site_url: str) -> None:
    page.goto(f"{site_url}/404.html")
    report = page.evaluate(MELODY_NETWORKS)
    fixed, many = report["fixed"], report["many"]

    # Same size, so that only the training differs.
    assert (fixed["size"], fixed["taps"]) == (many["size"], many["taps"])

    trained = fixed["waits"][0]
    assert fixed["at"][str(trained)]["right"] >= 0.99
    for wait, result in fixed["at"].items():
        # It answers at the same step wherever the cue is.
        assert result["start"] == trained + 8 and result["share"] >= 0.98, (wait, result)
        if 0 < abs(int(wait) - trained) < 13:
            assert result["right"] < 0.2, (wait, result)

    low, high = many["waits"]
    for wait in range(low, high + 1):
        result = many["at"][str(wait)]
        assert result["right"] >= 0.99, (wait, result)
        assert result["start"] == wait + 8 and result["share"] >= 0.98, (wait, result)

    # The first lets the tune go round a loop of 13 steps.
    assert fixed["taps"] == 13 and fixed["echo"] >= 0.95


def test_written_network_makes_no_mistakes(page: Page, site_url: str) -> None:
    """A sample; scripts/write_melody.py checks all 2,097,152 tunes."""

    page.goto(f"{site_url}/404.html")
    wrong = page.evaluate(
        """async () => {
          const { Narx, stream, correct } = await import("/assets/js/narx.js");
          const data = await (await fetch("/assets/data/tune.json")).json();
          const network = new Narx(data.written);
          let seed = 3;
          const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
          const tunes = Array.from({ length: 4000 }, () =>
            Array.from({ length: 7 }, () => Math.floor(random() * 8)));
          tunes.push(...Array.from({ length: 8 }, (_, note) => Array(7).fill(note)));
          let wrong = 0;
          tunes.forEach((tune, i) => {
            const wait = i % 40 ? 1 + (i % 60) : 1000;
            const { said } = network.run(stream(tune, wait, 14 + wait));
            // Silence until the cue, then the whole tune.
            if (correct(tune, wait, said) < 7 || said.slice(0, 7 + wait).some((note) => note < 8)) wrong += 1;
          });
          return wrong;
        }"""
    )
    assert wrong == 0


def test_boxes_open_and_answer(page: Page, site_url: str) -> None:
    _open_home(page, site_url)
    _scroll(page, "[data-inside]", 0, 0)
    trained, written = page.locator("[data-box='fixed']"), page.locator("[data-box='written']")
    expect(trained).to_be_visible()
    verdict = trained.locator("[data-box-verdict]")
    expect(verdict).to_have_text("7 of 7 on its test. Perfect. Now open the box.")

    # It plays once on arrival, and then the box opens.
    trained.scroll_into_view_if_needed()
    _scroll(page, "[data-box='fixed']", 0, 300)
    button = trained.locator("[data-box-open]")
    expect(button).to_have_attribute("aria-expanded", "true", timeout=15_000)
    expect(verdict).to_contain_text("Perfect score, wrong reason.")
    _set_slider(page, "#wait-fixed", 12)
    expect(trained.locator("[data-box-score]")).to_have_text("0 of 7")
    expect(verdict).to_contain_text("It still plays at step 27, 7 steps too late.")
    button.click()
    expect(button).to_have_attribute("aria-expanded", "false")

    _set_slider(page, "#wait-written", 150)
    expect(written.locator("[data-box-score]")).to_have_text("7 of 7")
    expect(written.locator("[data-box-verdict]")).to_contain_text("It holds 1155665")

    # A tune of the visitor's own; the note number is its digit.
    keys = written.locator("[data-box-keys] button")
    assert keys.count() == 8
    written.scroll_into_view_if_needed()
    for index in (7, 0, 3, 1, 6, 2, 5):
        keys.nth(index).click()
    expect(written.locator("[data-box-score]")).to_have_text("7 of 7")
    expect(written.locator("[data-box-verdict]")).to_contain_text("It holds 8142736")

    play = written.locator("[data-box-play]")
    play.click()
    expect(play).to_have_text("Stop")
    play.click()
    expect(play).to_have_text("Play")

    # The chart below is measured on the same networks.
    page.locator("[data-compare]").scroll_into_view_if_needed()
    text = page.locator("[data-waits-text]")
    expect(text).to_contain_text("written 100%", timeout=20_000)
    many, one = re.findall(r"trained at \w+ (\d+)%", text.inner_text())
    assert 100 > int(many) > int(one)


SEEDED = """
let seed = 20261230;
Math.random = () => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
"""


def test_trainer_statistics(page: Page, site_url: str) -> None:
    """What the page says about the two ways of training, over many starts."""

    page.add_init_script(SEEDED)
    page.goto(f"{site_url}/404.html")
    result = page.evaluate(
        """async () => {
          const { train, meanSquare, startWeights } = await import("/assets/js/adding.js");
          const set = (length) => Array.from({ length: 100 }, () => {
            const values = Float64Array.from({ length }, Math.random);
            const marks = new Uint8Array(length);
            marks[2] = 1;
            marks[14] = 1;
            return { length, values, marks, sum: values[2] + values[14] };
          });
          const off = (weights, length) => Math.sqrt(meanSquare(weights, set(length)));
          const many = [20, 25, 30, 35, 40, 45, 50, 55, 60];
          const learn = (lengths) => Array.from({ length: 24 }, () => {
            let state;
            for (state of train(lengths));
            return [off(state.weights, 40), off(state.weights, 200)];
          });
          return { size: startWeights().length, one: learn([40]), many: learn(many) };
        }"""
    )
    assert result["size"] == 11
    assert all(near < 0.05 for near, _ in result["one"])
    assert sum(far > 0.05 for _, far in result["one"]) > len(result["one"]) / 2
    assert all(near < 0.05 and far < 0.05 for near, far in result["many"])


def test_trainer_in_the_page(page: Page, site_url: str) -> None:
    page.add_init_script(SEEDED)
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/research.html")
    verdict = page.locator("[data-adding-verdict]")
    expect(verdict).to_contain_text("Choose how to train it")

    page.locator("[data-adding-train='one']").click()
    expect(verdict).to_contain_text("step 40", timeout=20_000)
    page.locator("[data-adding-train='many']").click()
    expect(verdict).to_contain_text("It holds the sum", timeout=20_000)
    _set_slider(page, "#ask-step", 200)
    said, actual = re.findall(r"\d\.\d\d", page.locator("[data-adding-answer]").inner_text())
    assert abs(float(said) - float(actual)) <= 0.02
    assert page.locator("[data-adding-equation] b").count() == 11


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
    expect(page.locator("[data-navigation]")).to_be_visible()
    for button in ("[data-menu-button]", "[data-theme-toggle]"):
        expect(page.locator(button)).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth") <= 391
    assert page.locator("main").inner_text().strip()
    context.close()
