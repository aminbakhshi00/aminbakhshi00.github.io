# Mohammadamin Alibakhshi — personal website

A small static academic site published with GitHub Pages at
[aminbakhshi00.github.io](https://aminbakhshi00.github.io/). All content comes
from the CV and lives in one file, `content/profile.yaml`; the pages are
rendered from Jinja templates into plain HTML, CSS, and vanilla JavaScript.

## Pages

| Page              | File                | What it holds                                            |
| ----------------- | ------------------- | -------------------------------------------------------- |
| About (home)      | `index.html`        | Portrait, position, biography, research interests, recent news |
| Research          | `research.html`     | Research areas, doctoral and thesis projects, code        |
| Publications      | `publications.html` | Journal articles, conference papers, and talks with status |
| CV                | `cv.html`           | Education, appointments, teaching, honors, skills         |
| Not found         | `404.html`          | Served by GitHub Pages for unknown paths                  |

The home page also carries an interactive simulation; see
[Interactive parts](#interactive-parts).

The home page leads with the person: who I am, what I work on, and how to get
in touch. Projects and publications have their own pages so the front page stays
short.

## Editing content

1. Edit `content/profile.yaml`.
2. Run `make build`.
3. Commit the changed `content/profile.yaml` **and** the regenerated HTML.

Nothing else needs to be touched for ordinary updates. Adding a nav page means
adding an entry under `pages:` and a matching template named after its `output`
value (for example `templates/research.html.j2`).

Publication status labels — published, accepted, under review, in preparation —
are explicit on purpose. Update them as work progresses.

### Portrait

`assets/images/portrait.jpg` (480×480, ~26 KB, displayed at 168 px) is generated
from `content/portrait-source.png` by `make portrait`. That script lifts the
subject off the warm studio backdrop of the original, recomposes the crop with
headroom, and sets it on a cool backdrop that matches the site palette. Replace
the source photo and re-run it:

```bash
make portrait   # rewrites assets/images/portrait.jpg
make build      # rebuilds the pages and the social card
```

The same photo is composited into the social preview card. A hand-made
`assets/images/portrait.jpg` also works — `.jpeg`, `.png`, `.webp`, and `.avif`
are all picked up — and with no photo at all the layout falls back to an initials
monogram. The full-resolution source is git-ignored and stays on your machine.

### Privacy

The page publishes the university email address and the city only. `CV.pdf` in
the repository root is intentionally git-ignored because it also carries a
personal email address and a street address. There is no CV download link; make
a sanitized PDF first if one is ever wanted.

## Stack

- **Jinja** renders `templates/base.html.j2` plus one template per page.
- **PyYAML** keeps content separate from layout.
- **Pillow** builds the Open Graph card and reads portrait dimensions.
- **Vanilla CSS and JavaScript** for layout, dark mode, the mobile menu, and
  the interactive parts below. Every page is complete without JavaScript.
- **GSAP and ScrollTrigger** (3.15.1) for timing and scroll on the home page
  only. Both files are in `assets/js/vendor/`, about 46 KB compressed, under
  GSAP's [standard license](https://gsap.com/standard-license).
- **Inter** for every piece of type on the site — headings, body, labels — set
  apart by weight, size, tracking, and case rather than by mixing families. The
  browser gets one self-hosted variable woff2 (48 KB, SIL OFL, weights 100–900);
  the static TTFs beside it are used only by the social-card builder. Nothing is
  fetched from Google Fonts.
- **Playwright, pytest, Axe, Beautiful Soup, djLint, and livereload** for local
  preview and checks.

No CDN requests, no trackers, no build step on the server.

### Interactive parts

| Where | What it does | File |
| ----- | ------------ | ---- |
| Home, top | A word drawn in dots, one per integer of a wave simulation. It runs forward, then backward, and returns to its exact starting state. | `assets/js/home.js` |
| Home, "How do you run a simulation backward?" | Scroll position is simulated time. Scrolling up steps the simulation back. | `assets/js/home.js` |
| Research, area cards | One small drawing per area; it plays when the pointer enters the card. | `assets/js/research.js` |
| Research, topics | Filters areas and projects by tag. | `assets/js/research.js` |

The simulation is in `assets/js/field.js`. It keeps two frames of 32-bit
integers and applies the same update rule in both directions, so no history is
stored. The counts on the page ("0 of 33,120 integers changed", the float and
fixed-precision comparison, the memory figures) are computed in the visitor's
browser, not typed in. The demo is an undamped wave and an illustration only; it
is not the REMAT integrator.

To change the word, edit `field.word` in `content/profile.yaml`; the scroll text
is under `story` in the same file. A tag appears in the topic filter once two
entries share it. Blue always means time running forward, and orange
(`--rewind`) time running backward. With reduced motion switched on, nothing
moves by itself.

### Colors

The palette lives entirely in the `:root` and `[data-theme="dark"]` token blocks
at the top of `assets/css/styles.css`: cool neutrals, a deep blue accent
(`#2453a6`, `#83aaf0` in dark), and green/violet/teal status chips. Change a
token and it propagates everywhere. Three files carry matching colors by hand —
`assets/images/favicon.svg`, the social-card constants in `scripts/build.py`,
and the `theme-color` meta tags in `templates/base.html.j2`.

## Local environment

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-dev.txt
PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/pw-browsers" \
  .venv/bin/python -m playwright install chromium
```

## Commands

```bash
make build       # render the pages, sitemap, and social card
make serve       # rebuild, serve on localhost, and open a browser
make test        # content, structure, link, responsive, and accessibility checks
make lint        # template lint
make portrait    # regenerate the portrait from content/portrait-source.png
make previews    # browser captures of every page into previews/
```

`make test` runs 70 checks, including an Axe accessibility audit of every page
in both light and dark themes, a no-horizontal-overflow check at 320, 768, and
1440 pixels wide, and checks that the simulation reverses to the exact integers
it started from and that the scroll text stays readable on small screens.

## Publishing

`index.html`, the other page files, `.nojekyll`, and `assets/` are served
directly from the branch root. Committing and pushing to the publishing branch
updates the live site; `.venv/` and `previews/` are ignored.
