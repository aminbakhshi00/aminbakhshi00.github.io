# Mohammadamin Alibakhshi — personal website

A small static academic site published with GitHub Pages at
[aminbakhshi00.github.io](https://aminbakhshi00.github.io/). All content comes
from the CV and lives in one file, `content/profile.yaml`; the pages are
rendered from Jinja templates into plain HTML, CSS, and vanilla JavaScript.

## Pages

| Page         | File                | What it holds                                               |
| ------------ | ------------------- | ----------------------------------------------------------- |
| Work (home)  | `index.html`        | Name and portrait, then three works with working experiments |
| Research     | `research.html`     | Every project, a network to train in the browser, code       |
| Publications | `publications.html` | Journal articles, conference papers, and talks with status   |
| CV           | `cv.html`           | Projects, education, appointments, teaching, honors, skills  |
| One per work | `relu-narx-networks.html`, `bit-reversible-simulation.html`, `composite-damage-machine-learning.html` | What the work is, in plain words, with its papers and links |
| Not found    | `404.html`          | Served by GitHub Pages for unknown paths                     |

The home page is a portfolio of three works, always in this order: ReLU NARX
networks (blue), bit-reversible simulation (orange), and CNN and LSTM models of
composites (carbon). It uses few words on purpose; the details are on the
research page. See [Interactive parts](#interactive-parts).

## Editing content

1. Edit `content/profile.yaml`.
2. Run `make build`.
3. Commit the changed `content/profile.yaml` **and** the regenerated HTML.

Nothing else needs to be touched for ordinary updates. Adding a nav page means
adding an entry under `pages:` and a matching template named after its `output`
value (for example `templates/research.html.j2`).

The home page texts are under `hello`, `narx`, `backward`, `layers`, `about`, and
`news`. The CV lists the entries under `project_groups` that have a `paper`.

A large title is a list of lines, each stretched to the same width. `stretch` is
the letter width (75 to 125) and `em` is how wide the line then is, in units of
its font size. The page measures it again after loading, so a rough value is
enough.

The pages of the three works are under `works`, and all use
`templates/work.html.j2`. They are not in the navigation bar; the home and research
pages link to them. They say only what the papers and the other pages already say.

Publication status labels — published, accepted, under review, in preparation —
are explicit on purpose. Update them as work progresses.

### Search engines

- Each page has its own `title` and a description of at most 165 characters.
- `structured_data()` in `scripts/build.py` describes the person, the site, and the
  papers that are out to search engines. A paper is included once it has
  `published_on` and `published_in`. Other spellings of the name are in
  `site.also_known_as`.
- The sitemap keeps the date of a page until its text changes.
- To connect Google Search Console, choose the "HTML tag" method, put the code in
  `site.google_verification`, build, and push. Then submit `sitemap.xml` there.

### Portrait

`assets/images/portrait.jpg` (480×480, ~26 KB) is generated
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
- **Mona Sans** for all type: one self-hosted variable font (SIL OFL) whose
  letters change width as well as weight. The social card uses the same file.
- **Playwright, pytest, Axe, Beautiful Soup, djLint, and livereload** for local
  preview and checks.

No CDN requests, no trackers, no build step on the server.

The build adds a code to the address of every style and script (`styles.css?v=…`),
made from the file's contents. Browsers keep files for ten minutes on GitHub Pages;
the code stops them from showing a new page with old files. Run `make build` after
changing anything in `assets/css/` or `assets/js/`.

### Interactive parts

| Where | What it does | File |
| ----- | ------------ | ---- |
| Home, top | One line runs through three doors: it loops, goes out and back, and breaks. Scrolling opens the first door. | `opening.js` |
| "One you can read." | A two-layer NARX network with three ReLU neurons is a light switch. Press the button, or take a part out to see what it was for. | `switch.js` |
| "We open it up." and "Or skip the training." | Two networks play a tune back after a silence, one trained and one with weights written by rule. Each opens to show how it keeps the tune. | `box.js`, `narx.js` |
| "Simulations that run backward" | Scroll position is simulated time. A word turns into waves, and undoing the steps brings it back exactly. | `undo.js`, `field.js` |
| "Composite damage, predicted fast" | A zoom from a wing to its fibers, and one fiber to pull until it breaks. | `layers.js`, `cell.js` |
| Research, "Train one yourself." | The browser trains an eleven-weight ReLU NARX network with Levenberg–Marquardt on the adding problem. | `adding.js` |

All of these are in `assets/js/`; `home.js` starts them and `kit.js` holds what
they share. Numbers that depend on a run (notes right, numbers changed, states
stored, stiffness left) are computed in the visitor's browser, not typed in.

The networks were made for this page. They are not networks from the papers.

The light switch is drawn by `templates/network.html.j2`, in a wide and an upright
layout, and its 16 weights are written in `assets/js/switch.js`. It follows the
notation of Hagan: input delays 0 and 1, feedback delay 1, a `poslin` layer and a
linear layer. `make test` checks that the drawing shows the weights that run.

| File | Networks | Made by |
| ---- | -------- | ------- |
| `assets/data/tune.json` | `fixed` and `many`: trained, 30 neurons, 13 feedback taps, 4,540 weights | `scripts/train_melody.py` (PyTorch, GPU) |
| `assets/data/tune.json` | `written`: 20 neurons, 1 feedback tap, 630 weights, no training | `scripts/write_melody.py`, which also checks all 2,097,152 tunes |

The wave is an illustration of exact reversal, not the REMAT integrator, and the
breaking fiber is a simplified simulation, not the published networks.

With reduced motion switched on, nothing moves by itself and the page is laid
out flat. Without JavaScript, or if a script fails to load, the text and the
light-switch drawing stay and the empty drawings are removed.

### Colors

The tokens are at the top of `assets/css/styles.css`: blue `#2a2bff`, orange
`#ff5a1f`, carbon `#17181c`, yellow `#ffd23f`, and near-black `#0e0f13`. Inside a
work the tokens change, so everything in it follows. Links are marked with a
patch of color behind the words, never with a line under them. The colors are
repeated by hand in the drawings (`assets/js/`), `assets/images/favicon.svg`, the
social-card constants in `scripts/build.py`, and the `theme-color` tags in
`templates/base.html.j2`.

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

`make test` runs 135 checks. They cover content and links, accessibility in both
themes and while the page is moving, layout from 320 to 1920 pixels wide, print,
reduced motion, and missing scripts. They also check that the simulation returns
to the exact numbers it started from and that the networks do what the page says.

## Publishing

`index.html`, the other page files, `.nojekyll`, and `assets/` are served
directly from the branch root. Committing and pushing to the publishing branch
updates the live site; `.venv/` and `previews/` are ignored.
