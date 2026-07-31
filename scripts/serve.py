#!/usr/bin/env python3
"""Build and serve the site with automatic browser reloads."""

from __future__ import annotations

import argparse
from pathlib import Path

from livereload import Server

try:
    from .build import ROOT, build_site
except ImportError:  # Support direct execution: python scripts/serve.py
    from build import ROOT, build_site


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="interface to bind")
    parser.add_argument("--port", default=8000, type=int, help="HTTP port")
    parser.add_argument(
        "--open",
        action="store_true",
        help="open the preview in the default browser",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    build_site()

    server = Server()
    server.watch(str(ROOT / "templates" / "**" / "*.j2"), build_site)
    server.watch(str(ROOT / "content" / "**" / "*.yaml"), build_site)
    server.watch(str(ROOT / "content" / "**" / "*.yml"), build_site)
    server.watch(str(ROOT / "assets" / "**" / "*"))
    server.watch(str(ROOT / "index.html"))

    preview_url = f"http://{args.host}:{args.port}"
    print(f"Serving {Path(ROOT).name} at {preview_url}")
    server.serve(
        root=str(ROOT),
        host=args.host,
        port=args.port,
        open_url_delay=1 if args.open else None,
    )


if __name__ == "__main__":
    main()
