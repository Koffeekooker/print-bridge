#!/bin/bash
# WebAssembly build of the Mini-Slicer (build/wasm/minislicer.js + .wasm). usage: build-wasm.sh [target]
#   WASM_VARIANT=asan build-wasm.sh   -> build/wasm-asan, with AddressSanitizer (diagnosis only)
set -e
cd "$(dirname "$0")"
source "$HOME/Projekte/tools/emsdk/emsdk_env.sh" > /dev/null 2>&1
DEPS=$HOME/Projekte/tools/deps/wasm
B=build/wasm${WASM_VARIANT:+-$WASM_VARIANT}
# Memory64 already for CMake's compiler check, so that CMAKE_SIZEOF_VOID_P is 8 like the libraries
F="-sMEMORY64=1"; LF=""
[ "$WASM_VARIANT" = asan ] && { F="$F -fsanitize=address"; LF="-fsanitize=address -sASSERTIONS=1"; }
EXTRA=(-DCMAKE_C_FLAGS="$F" -DCMAKE_CXX_FLAGS="$F" -DCMAKE_EXE_LINKER_FLAGS="$LF")
mkdir -p build
emcmake cmake -S . -B $B -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=$DEPS -DCMAKE_FIND_ROOT_PATH=$DEPS "${EXTRA[@]}" \
    > $B-configure.log 2>&1 || { tail -40 $B-configure.log; exit 1; }
cmake --build $B -j$(sysctl -n hw.ncpu 2>/dev/null || nproc) -- -k 0 ${1:+$1} > $B-build.log 2>&1
