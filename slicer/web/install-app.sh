#!/bin/bash
# Puts the Mini-Slicer into the Print Bridge app (after build-wasm.sh and web/package.sh):
#   vendor/slicer/   module, client, settings, profiles  (served by GitHub Pages)
#   sw-slicer.js     service worker part (cross-origin isolation, slicer cache), with the
#                    hash of the slicer files in the cache name
# Then build the app itself from the stl-viewer repository: ./publish-print-bridge.sh ../print-bridge
# usage: slicer/web/install-app.sh
set -e
cd "$(dirname "$0")/.."
SRC=build/web
APP=..
FILES="minislicer.js minislicer.wasm minislicer-client.js slicer-settings.js profiles.json"
for f in $FILES; do [ -f $SRC/$f ] || { echo "$SRC/$f missing - run web/package.sh first"; exit 1; }; done
mkdir -p $APP/vendor/slicer
for f in $FILES; do cp $SRC/$f $APP/vendor/slicer/; done
HASH=$(cd $APP/vendor/slicer && cat $FILES | python3 -c 'import hashlib,sys; print(hashlib.sha1(sys.stdin.buffer.read()).hexdigest()[:8])')
sed "s/@HASH@/$HASH/" web/sw-slicer.js > $APP/sw-slicer.js
echo "Mini-Slicer $HASH in vendor/slicer:"
(cd $APP/vendor/slicer && ls -l $FILES | awk '{printf "  %-22s %6.1f MB\n", $9, $5/1048576}')
