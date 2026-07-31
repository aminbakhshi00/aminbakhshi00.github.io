PYTHON := .venv/bin/python

.PHONY: build serve test lint previews

build:
	$(PYTHON) scripts/build.py

serve: build
	$(PYTHON) scripts/serve.py --open

test: build
	$(PYTHON) -m pytest

lint:
	.venv/bin/djlint templates/index.html.j2 --profile=jinja --lint

previews: build
	$(PYTHON) scripts/capture_previews.py
