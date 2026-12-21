#!/bin/bash
# App test of the Print Bridge on the Mac (see app-test.py). Run it after every
# publish-print-bridge.sh, before committing. Needs Google Chrome in /Applications.
# The first run sets up a Python environment in ~/Projekte/tools/apptest-venv
# (Playwright without its own browser, plus what the Mac service needs).
# usage: bash slicer/web/app-test.sh [MODEL.stl]
set -e
V=$HOME/Projekte/tools/apptest-venv
if [ ! -x $V/bin/python ]; then
  PY=$(command -v python3.13 || command -v /opt/homebrew/bin/python3.13 || command -v python3)
  $PY -m venv $V
  PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 $V/bin/pip -q install playwright fastapi uvicorn python-multipart httpx
fi
exec $V/bin/python "$(dirname "$0")/app-test.py" "$@"
