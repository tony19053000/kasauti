# Makes a Python environment for this project only. run.sh and results.sh use it; you do not need to start it yourself.
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null && [ ! -x .venv/bin/python ]; then
  echo "Kasauti needs Python 3.12 or newer. Install it, then try again." >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then
    uv venv --python "$(command -v python3)" .venv
  else
    python3 -m venv --without-pip .venv
  fi
fi

if [ ! -e .venv/installed ] || [ requirements.txt -nt .venv/installed ]; then
  if command -v uv >/dev/null; then
    uv pip install --python .venv/bin/python -r requirements.txt
  else
    python3 -m pip --python .venv/bin/python install -r requirements.txt
  fi
  touch .venv/installed
fi
