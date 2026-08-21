#!/usr/bin/env python3
"""Capture deterministic desktop and mobile previews of the built site."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PREVIEW_DIR = ROOT / "previews"
LOCAL_BROWSERS = ROOT / ".venv" / "pw-browsers"
if LOCAL_BROWSERS.is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(LOCAL_BROWSERS))

from playwright.sync_api import sync_playwright  # noqa: E402


class QuietRequestHandler(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


def main() -> None:
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build.py")],
        cwd=ROOT,
        check=True,
    )
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    handler = partial(QuietRequestHandler, directory=str(ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    url = f"http://{host}:{port}"

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for page_name in ("index", "research", "publications", "cv"):
                for suffix, viewport, color_scheme, full_page in (
                    ("desktop", {"width": 1440, "height": 900}, "light", True),
                    ("mobile", {"width": 390, "height": 844}, "light", True),
                    ("dark", {"width": 1440, "height": 900}, "dark", False),
                ):
                    context = browser.new_context(
                        viewport=viewport,
                        device_scale_factor=1,
                        color_scheme=color_scheme,
                        reduced_motion="reduce",
                    )
                    page = context.new_page()
                    page.goto(f"{url}/{page_name}.html", wait_until="networkidle")
                    filename = f"{page_name}-{suffix}.png"
                    page.screenshot(
                        path=PREVIEW_DIR / filename,
                        animations="disabled",
                        full_page=full_page,
                    )
                    context.close()
                    print(f"Captured previews/{filename}")
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
