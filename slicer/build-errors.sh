#!/bin/bash
# Summarise a native build: first error per file.
cd "$(dirname "$0")"
grep -E "^[^ ].*(error:|fatal error)" build/native-build.log | sed -E 's/^.*\/(orca|slicer|native)\///' | awk -F: '!seen[$1]++' | head -${1:-40}
echo "errors: $(grep -c 'error:' build/native-build.log), undefined: $(grep -c 'Undefined symbols\|undefined reference' build/native-build.log)"
