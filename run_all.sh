#!/usr/bin/env bash
# Run from the project folder. Arguments go to the panel script.
set -euo pipefail
PY=${PY:-.venv/bin/python}
LISTINGS=${LISTINGS:-data/raw/listings_sample_1000.csv}
MONTHLY=${MONTHLY:-data/raw/monthly_rates_1000.csv}
"$PY" src/01_explore_airroi.py --listings "$LISTINGS" --monthly "$MONTHLY"
"$PY" src/02_assign_geographies.py --listings "$LISTINGS"
if [ -d data/raw/insideairbnb ]; then
    "$PY" src/05_validate_insideairbnb.py --monthly "$MONTHLY"
fi
"$PY" src/03_build_panel.py --monthly "$MONTHLY" "$@"
"$PY" src/04_figures.py
