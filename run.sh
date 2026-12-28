#!/usr/bin/env bash
# Sets up a project-only Python environment, then starts Kasauti on http://127.0.0.1:8000 (another port: PORT=8010 ./run.sh)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
. ./setup.sh

# Without a live Patram the app uses its saved real answers: for the samples, and for the 132 pages of the final test
# (evaluation/new_final/data/), which can be uploaded too.
# Optional private settings: PATRAM_URL, PATRAM_MODEL, PATRAM_KEY, KASAUTI_PASS_MARK
if [ -f .env ]; then set -a; . ./.env; set +a; fi

exec .venv/bin/python -m uvicorn evaluation.saved_app:create --factory --host 127.0.0.1 --port "${PORT:-8000}"
