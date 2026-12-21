#!/bin/bash
# Summarise a build: first error per file. usage: build-errors.sh [native|wasm] [lines]
cd "$(dirname "$0")"
L=build/${1:-native}-build.log
grep -E "^[^ ].*(error:|fatal error)" $L | sed -E 's/^.*\/(orca|slicer|native|wasm)\///' | awk -F: '!seen[$1]++' | head -${2:-40}
echo "errors: $(grep -c 'error:' $L), undefined: $(grep -c 'Undefined symbols\|undefined reference\|undefined symbol' $L)"
