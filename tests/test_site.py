"""Structural, asset, accessibility, and responsive checks for the site."""

from __future__ import annotations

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


def test_projects_are_ranked_the_same_everywhere(
    soups: dict[str, BeautifulSoup],
) -> None:
    """ReLU NARX networks first, reversible integration second, composites third."""

    ranks = {
        "index.html": ("relu narx networks", "bit-reversible", "cnn and lstm surrogate"),
        "research.html": ("memory in relu narx", "reversible computational", "surrogate models for"),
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


@pytest.mark.parametrize("name", NAV_PAGES)
def test_reveals_leave_nothing_hidden(page: Page, site_url: str, name: str) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/{name}")
    height = page.evaluate("document.documentElement.scrollHeight")
    for top in range(0, height + 900, 600):
        page.evaluate("(top) => scrollTo({ top, behavior: 'instant' })", top)
        page.wait_for_timeout(60)
    expect(page.locator(".reveal")).to_have_count(0, timeout=5_000)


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


@pytest.mark.parametrize("webgl", (True, False))
def test_home_field_returns_to_its_start(
    page: Page, site_url: str, webgl: bool
) -> None:
    if not webgl:
        page.add_init_script(
            """
            const real = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function (type, ...rest) {
              return type.startsWith("webgl") ? null : real.call(this, type, ...rest);
            };
            """
        )
    # Scripts arrive late on a real connection; the sequence must still play.
    def deliver_late(route: Route) -> None:
        time.sleep(0.5)
        route.continue_()

    page.route("**/assets/js/home.js", deliver_late)
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/index.html")
    hero = page.locator("[data-hero]")
    button = page.locator("[data-field-button]")
    result = page.locator("[data-field-result]")
    changed = re.compile(r"^0 of [\d,]+ integers changed$")

    # The arrival sequence plays once, all the way out, and settles.
    page.wait_for_function(
        "Number(document.querySelector('[data-field-step]').textContent) >= 280",
        timeout=10_000,
    )
    expect(result).to_have_text(changed, timeout=15_000)
    expect(hero).to_have_attribute("data-time", "rest")

    # A visitor's disturbance is undone as well.
    box = page.locator("[data-field-slot]").bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + 200, box["y"] + 40)
    page.mouse.move(box["x"] + 700, box["y"] + 90, steps=12)
    expect(hero).to_have_attribute("data-time", "forward")
    expect(button).to_have_text("Reverse time")
    button.click()
    expect(hero).to_have_attribute("data-time", "backward")
    # Moving on after the click does not cancel the reversal.
    page.mouse.move(box["x"] + 600, box["y"] + 60, steps=6)
    expect(hero).to_have_attribute("data-time", "backward")
    expect(result).to_have_text(changed, timeout=15_000)


def test_scroll_story_runs_forward_then_back(page: Page, site_url: str) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/index.html")
    clock = page.locator("[data-story-clock]")
    direction = page.locator("[data-story-direction]")

    def scroll_to(progress: float) -> None:
        page.evaluate(
            """(progress) => {
              const box = document.querySelector("[data-story-track]").getBoundingClientRect();
              const top = scrollY + box.top + progress * (box.height - innerHeight);
              scrollTo({ top, behavior: "instant" });
            }""",
            progress,
        )

    scroll_to(0.44)
    expect(clock).to_have_text("640", timeout=10_000)
    expect(direction).to_have_text("forward")
    expect(page.locator("[data-story-all]")).to_have_text("49.6 MB")

    scroll_to(1)
    expect(clock).to_have_text("000", timeout=10_000)
    expect(direction).to_have_text("backward")
    expect(page.locator("[data-story-proof]")).to_be_visible()
    expect(page.locator("[data-story-fixed-count]")).to_have_text("0")
    assert int(page.locator("[data-story-float-count]").inner_text().replace(",", "")) > 1000

    # Jumping straight past the turning point still reports the whole run.
    page.evaluate("scrollTo({ top: 0, behavior: 'instant' })")
    page.wait_for_timeout(900)
    scroll_to(1)
    expect(clock).to_have_text("000", timeout=10_000)
    expect(page.locator("[data-story-all]")).to_have_text("49.6 MB")

    # The dark section takes the masthead with it, and gives it back.
    expect(page.locator("[data-header]")).to_have_class(re.compile("is-over-dark"))
    page.evaluate("scrollTo({ top: 0, behavior: 'instant' })")
    expect(page.locator("[data-header]")).not_to_have_class(re.compile("is-over-dark"))


def test_reduced_motion_keeps_everything_still(page: Page, site_url: str) -> None:
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_page_without_errors(page, f"{site_url}/index.html")
    expect(page.locator("[data-story]")).to_have_class(re.compile("is-still"))
    page.wait_for_timeout(1500)
    expect(page.locator("[data-hero]")).to_have_attribute("data-time", "rest")
    page.locator("[data-field-slot]").click()
    page.wait_for_timeout(300)
    expect(page.locator("[data-hero]")).to_have_attribute("data-time", "rest")
    assert page.locator("[data-field-step]").inner_text() == "0"
    expect(page.locator("[data-story-proof]")).to_be_visible()
    # The memory figure belongs to the step shown next to it.
    step = int(page.locator("[data-story-clock]").inner_text())
    assert page.locator("[data-story-all]").inner_text() == f"{step * 176 * 110 * 4 / 1e6:.1f} MB"
    assert page.locator(".reveal").count() == 0
    # The melody is shown whole, and plays only when asked.
    page.locator("[data-tune-player]").scroll_into_view_if_needed()
    expect(page.locator("[data-roll='many']")).to_have_attribute("data-ready", "")
    page.wait_for_timeout(500)
    expect(page.locator("[data-tune-play]")).to_have_text("Play")


@pytest.mark.parametrize(
    ("width", "height"), ((375, 553), (390, 844), (844, 390), (1024, 768), (1280, 680))
)
def test_story_text_is_never_covered(
    page: Page, site_url: str, width: int, height: int
) -> None:
    """Every caption is fully readable, clear of the pinned plate, at some point."""

    page.set_viewport_size({"width": width, "height": height})
    _open_page_without_errors(page, f"{site_url}/index.html")
    covered = page.evaluate(
        """() => {
          const stage = document.querySelector("[data-story-stage]");
          const inner = stage.querySelector(".stage-inner");
          const header = document.querySelector("[data-header]");
          const track = document.querySelector("[data-story-track]");
          const steps = [...document.querySelectorAll("[data-story-step]")];
          const seen = new Set();
          const top = scrollY + track.getBoundingClientRect().top - innerHeight;
          for (let y = top; y < top + track.offsetHeight + innerHeight * 2; y += 12) {
            scrollTo({ top: y, behavior: "instant" });
            const plate = inner.getBoundingClientRect();
            const bar = header.getBoundingClientRect().bottom;
            for (const step of steps) {
              const first = step.firstElementChild.getBoundingClientRect();
              const last = step.lastElementChild.getBoundingClientRect();
              const beside = first.right <= plate.left || first.left >= plate.right;
              const clear = beside || first.top >= plate.bottom || last.bottom <= plate.top;
              if (clear && first.top >= bar && last.bottom <= innerHeight) {
                seen.add(step.dataset.storyStep);
              }
            }
          }
          return steps.map((step) => step.dataset.storyStep).filter((id) => !seen.has(id));
        }"""
    )
    assert covered == []


@pytest.mark.parametrize("blocked", ("vendor/gsap.min.js", "home.js"))
def test_home_page_recovers_when_a_script_is_missing(
    page: Page, site_url: str, blocked: str
) -> None:
    page.route(f"**/{blocked}", lambda route: route.abort())
    page.goto(f"{site_url}/index.html")
    expect(page.locator("html")).not_to_have_class(re.compile(r"\bsim\b"))
    expect(page.locator("[data-story-stage]")).to_be_hidden()
    expect(page.locator("[data-field-console]")).to_be_hidden()
    expect(page.locator(".story-live").first).to_be_hidden()
    expect(page.locator(".story-step h3").first).to_be_visible()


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


def test_topic_filter_shows_only_matching_entries(page: Page, site_url: str) -> None:
    _open_page_without_errors(page, f"{site_url}/research.html")
    entries = page.locator("[data-tags]")
    total = entries.count()
    topics = page.locator("[data-topic]")
    assert topics.count() > 1

    for index in range(topics.count()):
        topic = topics.nth(index)
        name = topic.get_attribute("data-topic")
        stated = int(topic.locator(".topic-count").inner_text())
        topic.click()
        expect(topic).to_have_attribute("aria-pressed", "true")
        visible = page.locator("[data-tags]:visible")
        expect(visible).to_have_count(stated)
        for entry in visible.all():
            assert name in (entry.get_attribute("data-tags") or "").split("|")

    # Choosing the same topic again clears the filter.
    topics.last.click()
    expect(page.locator("[data-tags]:visible")).to_have_count(total)

    # A tag inside an entry works the same way.
    page.locator("[data-tags] button.tag", has_text="LSTM").first.click()
    expect(page.locator('[data-topic="LSTM"]')).to_have_attribute("aria-pressed", "true")


MELODY_NETWORKS = """
async () => {
  const { Narx, stream, usualScores } = await import("/assets/js/tune.js");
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


def test_melody_networks_do_what_the_page_says(page: Page, site_url: str) -> None:
    page.goto(f"{site_url}/404.html")
    report = page.evaluate(MELODY_NETWORKS)
    fixed, many = report["fixed"], report["many"]
    names = {network["id"]: network["detail"] for network in PROFILE["tune"]["networks"]}

    # Same size, so that only the training differs.
    assert (fixed["size"], fixed["taps"]) == (many["size"], many["taps"])

    trained = fixed["waits"][0]
    assert names["fixed"] == f"always {trained} steps"
    assert fixed["at"][str(trained)]["right"] >= 0.99
    for wait, result in fixed["at"].items():
        # It answers at the same step wherever the cue is.
        assert result["start"] == trained + 8 and result["share"] >= 0.98, (wait, result)
        if 0 < abs(int(wait) - trained) < 13:
            assert result["right"] < 0.2, (wait, result)

    low, high = many["waits"]
    assert names["many"] == f"{low} to {high} steps"
    for wait in range(low, high + 1):
        result = many["at"][str(wait)]
        assert result["right"] >= 0.99, (wait, result)
        assert result["start"] == wait + 8 and result["share"] >= 0.98, (wait, result)


    # The first lets the tune go round; the second holds a steady pattern.
    assert fixed["taps"] == 13
    assert fixed["echo"] >= 0.95 and many["echo"] < 0.4, (fixed["echo"], many["echo"])
    assert many["steady"] >= 0.85, many["steady"]


def _open_melody(page: Page, site_url: str) -> None:
    _open_page_without_errors(page, f"{site_url}/index.html")
    page.locator("[data-tune-player]").scroll_into_view_if_needed()
    expect(page.locator("[data-roll='many']")).to_have_attribute("data-ready", "")


def _set_slider(page: Page, selector: str, value: int) -> None:
    page.locator(selector).evaluate(
        """(slider, value) => {
          slider.value = value;
          slider.dispatchEvent(new Event("input", { bubbles: true }));
        }""",
        value,
    )


def test_melody_player_responds(page: Page, site_url: str) -> None:
    page.set_viewport_size({"width": 1440, "height": 900})
    _open_melody(page, site_url)
    verdict = page.locator("[data-tune-verdict]")
    first = page.locator("[data-tune-score='fixed']")
    second = page.locator("[data-tune-score='many']")

    # Played once on arrival, then the result is stated.
    expect(verdict).to_contain_text("could not tell them apart", timeout=15_000)
    expect(first).to_have_text("7 of 7 right")
    expect(second).to_have_text("7 of 7 right")

    _set_slider(page, "#tune-wait", 12)
    expect(verdict).to_contain_text("answers at step 27, as it always does, 7 steps after it should")
    expect(first).to_have_text("0 of 7 right")
    expect(second).to_have_text("7 of 7 right")

    # A tune of the visitor's own.
    keys = page.locator("[data-tune-keys] button")
    assert keys.count() == 8
    for index in (7, 0, 3, 1, 6, 2, 5):
        keys.nth(index).click()
    expect(second).to_have_text("7 of 7 right")

    # The cue can be dragged.
    box = page.locator("[data-roll='input']").bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] * 19 / 54, box["y"] + 40)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 26 / 54, box["y"] + 40, steps=8)
    page.mouse.up()
    expect(page.locator("[data-tune-wait]")).to_have_text("19 steps")
    expect(first).to_have_text("7 of 7 right")

    page.locator("[data-tune-play]").click()
    expect(page.locator("[data-tune-play]")).to_have_text("Stop")
    page.locator("[data-tune-play]").click()
    expect(page.locator("[data-tune-play]")).to_have_text("Play")
    expect(verdict).to_contain_text("could not tell them apart")


def test_melody_text_remains_when_the_networks_are_missing(page: Page, site_url: str) -> None:
    page.route("**/tune.json", lambda route: route.abort())
    page.goto(f"{site_url}/index.html")
    page.locator("#tune").scroll_into_view_if_needed()
    expect(page.locator("[data-tune-player]")).to_be_hidden()
    expect(page.locator(".tune-notes h3").first).to_be_visible()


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

    # It steps aside while the page is filtered by topic.
    page.locator("[data-topic='LSTM']").click()
    expect(page.locator("[data-adding]")).to_be_hidden()
    page.locator("[data-topic='LSTM']").click()
    expect(page.locator("[data-adding]")).to_be_visible()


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
