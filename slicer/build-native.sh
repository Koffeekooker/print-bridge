#!/bin/bash
# Native build of the Mini-Slicer command line tool (macOS/Linux). usage: build-native.sh [target]
set -e
cd "$(dirname "$0")"
cmake -S . -B build/native -G Ninja -DCMAKE_PREFIX_PATH=$HOME/Projekte/tools/deps/native > build/native-configure.log 2>&1 || { mkdir -p build; tail -40 build/native-configure.log; exit 1; }
cmake --build build/native -j$(sysctl -n hw.ncpu 2>/dev/null || nproc) -- -k 0 ${1:+$1} > build/native-build.log 2>&1
