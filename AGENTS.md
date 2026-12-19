# Project Rules

## Python environment
- Always use `uv` inside `data-collection/` (`uv sync`, `uv run python ...`). Do not use `pip` or `python -m venv`.

## Structure
- `web/`: Static frontend deployed to GitHub Pages (HTML/CSS/JS + GeoJSON data under `web/data/`). No build step is required.
- `data-collection/`: Python scripts, manifest, and parsed GeoJSON builders.

## Safety
- Never commit secrets, API tokens, local `.venv/`, or raw municipal Shapefile (`taipei_shp/`) dumps.
- Preserve verbatim official text in GeoJSON properties and display the on-site street sign disclaimer.
