PYTHON := .venv/bin/python

.PHONY: build serve test lint portrait previews

build:
	$(PYTHON) scripts/build.py

serve: build
	$(PYTHON) scripts/serve.py --open

test: build
	$(PYTHON) -m pytest

lint:
	.venv/bin/djlint templates --lint

portrait:
	$(PYTHON) scripts/prepare_portrait.py

previews: build
	$(PYTHON) scripts/capture_previews.py
