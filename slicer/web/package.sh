#!/bin/bash
# Collects the browser files of the Mini-Slicer into build/web (module, worker, profiles, test page).
# usage: web/package.sh      (after build-wasm.sh)
set -e
cd "$(dirname "$0")/.."
OUT=build/web
mkdir -p $OUT/test-parts
cp build/wasm/minislicer.js build/wasm/minislicer.wasm web/minislicer-client.js web/slicer-settings.js web/test.html $OUT/
python3 profiles/make-bundle.py "$HOME/Projekte/orca-2.5.3/resources/profiles" build/profiles --pack $OUT/profiles.json
for f in cube20 benchy kaffeeclip-clip boxhex-box bunny; do cp "$HOME/Projekte/slicer-tests/parts/$f.stl" $OUT/test-parts/; done
ls -la $OUT
