# Mohammadamin Alibakhshi — personal research website

A lightweight academic portfolio built from the CV content in
`content/profile.yaml`. The generated site is plain HTML, CSS, and vanilla
JavaScript, so GitHub Pages can serve it directly without a server-side runtime.

## Stack choice

The selected approach is a small, Python-based static build:

- **Jinja** renders the HTML template.
- **PyYAML** keeps CV-derived content separate from layout.
- **Pillow** generates the Open Graph/social preview card.
- **Vanilla CSS and JavaScript** provide the responsive layout, theme switch,
  reversible-state interaction, scroll reveals, mobile navigation, and
  publication filters.
- **Playwright, pytest, Axe, Beautiful Soup, djLint, LinkChecker, and
  livereload** provide local preview and quality checks.

There are no production packages, JavaScript frameworks, or CDN dependencies.
That keeps the deployed site fast and makes it a natural fit for the existing
GitHub Pages repository.

Other builders are worth considering only if the site grows:

- **Pelican** is the best Python alternative if a regular news or blog archive
  is added.
- **Astro** is a strong component-based option for a much larger site, but it
  requires Node and a separate deployment build.
- **MkDocs Material** is excellent for project documentation, not for this
  personal research portfolio.
- **Jekyll** works natively with GitHub Pages but adds a Ruby toolchain without
  improving this single-page site.

## Local environment

The repository uses an isolated `.venv` (Python 3.13). Recreate it with:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-dev.txt
PLAYWRIGHT_BROWSERS_PATH="$PWD/.venv/pw-browsers" \
  .venv/bin/python -m playwright install chromium
```

All Python packages and the test browser are kept beneath `.venv`.

## Common commands

```bash
make build       # render index.html and the social card
make serve       # rebuild, serve locally, and open a browser
make test        # semantic, responsive, browser, and accessibility checks
make lint        # template lint
make previews    # exact desktop/mobile/full-page browser captures
```

Without `make`, the equivalent preview command is:

```bash
.venv/bin/python scripts/serve.py --open
```

## Content and privacy

Edit `content/profile.yaml`, then run `make build`. Publication labels such as
“published,” “presentation,” “in preparation,” and “under review” are kept
explicit and should be updated when their status changes.

The source `CV.pdf` is intentionally ignored because it includes more contact
information than the public page. The website publishes one university email
address and city/state only. Create a separately sanitized PDF before adding a
public CV-download link.

## Publishing

The generated `index.html`, `.nojekyll`, and `assets/` directory are ready for
GitHub Pages branch-root publishing. A normal commit and push to the configured
publishing branch will update the site; the local `.venv` is ignored.
