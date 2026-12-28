#!/usr/bin/env bash
# Prints all results from Patram's saved replies. No GPU is needed.
#   ./results.sh                 first the new final test (the result), then the older sets (practice)
#   ./results.sh --new-only      only the new final test; needs no download
#   ./results.sh --split final   only one older set, with all details
# The older sets need the public receipts. The first start downloads them (234 MB).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
. ./setup.sh

case "${1:-}" in
  "") .venv/bin/python -B evaluation/new_final/reproduce.py
      printf '\n\nOLDER SETS. Their pages were used to improve version 2, so these numbers are practice, not a result.\n' ;;
  --new-only) exec .venv/bin/python -B evaluation/new_final/reproduce.py ;;
esac

receipts=public_benchmark/cord_v2
file=test-00000-of-00001-9c204eb3f4e11791.parquet
count() { find "$receipts/dev" "$receipts/final" -name 'receipt_*' 2>/dev/null | wc -l; }
if [ "$(count)" -lt 100 ]; then
  if [ ! -f "$receipts/$file" ]; then
    echo "Downloading the public CORD v2 receipts (234 MB, CC BY 4.0) ..."
    curl -fL --retry 3 -o "$receipts/$file.part" \
      "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/7f0115a4b758a71d6473b8d085751692da2fef98/data/$file"
    mv "$receipts/$file.part" "$receipts/$file"
  fi
  if command -v uv >/dev/null; then uv pip install -q --python .venv/bin/python pyarrow
  else python3 -m pip --python .venv/bin/python install -q pyarrow; fi
  .venv/bin/python public_benchmark/extract.py  # stops if the file is not exactly the published one
fi

echo
echo "HOW TO READ THE OLDER TABLES. \"Wrong among accepted\" is our scorer's worst case. It matches values by their label, so it also counts"
echo "rightly read values as wrong, such as sheet numbers and column numbers. It is not the number of misread values, least of all for"
echo "Patram alone. Those were counted one by one only for the new final test (evaluation/new_final/audit/)."
echo
exec .venv/bin/python evaluation/run.py "$@"
