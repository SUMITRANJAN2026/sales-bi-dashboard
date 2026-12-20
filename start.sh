#!/usr/bin/env bash
# Start with: bash start.sh
set -e
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
    PY=""
    for c in python3 python3.14 python3.13 python3.12 python; do
        if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
            PY="$c"; break
        fi
    done
    if [ -z "$PY" ]; then
        echo "Python 3.12 or newer is needed: https://www.python.org/downloads/"
        exit 1
    fi
    echo "First start: preparing the app. This needs internet and takes a few minutes."
    "$PY" -m venv .venv
fi
if [ ! -f .venv/installed.txt ]; then
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
    echo ok > .venv/installed.txt
fi
echo "Starting the dashboard. Press Ctrl+C to stop."
exec .venv/bin/python -m streamlit run app.py "$@"
