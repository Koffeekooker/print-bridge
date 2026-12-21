#!/bin/bash
# Builds the third-party libraries the trimmed libslic3r needs.
# Versions follow OrcaSlicer 2.5.3 (deps/*/*.cmake).
# usage: build-deps.sh native|wasm [package...]
# Sources are cached in ~/Projekte/tools/deps/src, results go to ~/Projekte/tools/deps/<target>.
set -euo pipefail
TARGET=${1:?native|wasm}; shift || true
ROOT=$HOME/Projekte/tools/deps
SRC=$ROOT/src; PREFIX=$ROOT/$TARGET; BUILD=$ROOT/build-$TARGET
mkdir -p "$SRC" "$PREFIX" "$BUILD"
JOBS=$(sysctl -n hw.ncpu 2>/dev/null || nproc)

if [ "$TARGET" = wasm ]; then
  source "$HOME/Projekte/tools/emsdk/emsdk_env.sh" >/dev/null 2>&1
  # the Emscripten toolchain only searches inside CMAKE_FIND_ROOT_PATH
  CMAKE=(emcmake cmake -DCMAKE_FIND_ROOT_PATH="$PREFIX")
  # native wasm exceptions (faster than JS-emulated ones) and 64-bit WebAssembly (Memory64: size_t and
  # long are 64 bit as on the Mac; Orca's code is only tested on 64-bit systems); must match the slicer build
  CFLAGS_EXTRA="-pthread -fwasm-exceptions -sMEMORY64=1"
else
  CMAKE=(cmake)
  CFLAGS_EXTRA=""
fi

fetch() { # name url sha256
  local f="$SRC/$(basename "$2")"
  [ -f "$f" ] || curl -fsSL -o "$f.part" "$2" && [ -f "$f" ] || mv "$f.part" "$f"
  echo "$3  $f" | shasum -a 256 -c - >/dev/null || { echo "checksum mismatch $f"; exit 1; }
  local d="$SRC/$1"
  if [ ! -d "$d" ]; then
    mkdir -p "$d.tmp"
    case "$f" in *.zip) unzip -q "$f" -d "$d.tmp";; *) tar xzf "$f" -C "$d.tmp";; esac
    mv "$d.tmp"/* "$d"; rmdir "$d.tmp"
  fi
}

cm() { # name srcdir extra-args...
  local n=$1 s=$2; shift 2
  [ -f "$PREFIX/.done-$n" ] && { echo "skip $n"; return; }
  rm -rf "$BUILD/$n"
  "${CMAKE[@]}" -S "$s" -B "$BUILD/$n" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_PREFIX_PATH="$PREFIX" -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DCMAKE_OSX_DEPLOYMENT_TARGET=14.0 \
    -DCMAKE_C_FLAGS="$CFLAGS_EXTRA" -DCMAKE_CXX_FLAGS="$CFLAGS_EXTRA" \
    -DCMAKE_POLICY_VERSION_MINIMUM=3.5 "$@" > "$BUILD/$n.configure.log" 2>&1 \
    || { tail -30 "$BUILD/$n.configure.log"; exit 1; }
  cmake --build "$BUILD/$n" -j"$JOBS" > "$BUILD/$n.build.log" 2>&1 \
    || { grep -m5 -B2 -A5 "error" "$BUILD/$n.build.log"; exit 1; }
  cmake --install "$BUILD/$n" > /dev/null
  touch "$PREFIX/.done-$n"; echo "ok $n"
}

do_zlib() {
  fetch zlib https://github.com/madler/zlib/archive/refs/tags/v1.2.13.zip c2856951bbf30e30861ace3765595d86ba13f2cf01279d901f6c62258c57f4ff
  # zlib 1.2.13 defines fdopen as NULL on current macOS SDKs; drop the TARGET_OS_MAC branch
  sed -i.bak 's/#if defined(MACOS) || defined(TARGET_OS_MAC)/#if defined(MACOS)/' "$SRC/zlib/zutil.h"
  cm zlib "$SRC/zlib" -DSKIP_INSTALL_FILES=ON
  rm -f "$PREFIX"/lib/libz.*dylib "$PREFIX"/lib/libz.so*
}
do_png() {
  fetch png https://github.com/glennrp/libpng/archive/refs/tags/v1.6.59.zip 6fd97a1e5e2ac55cec0a538a9800a351eb3844086736291844ebd12db72ba433
  cm png "$SRC/png" -DPNG_SHARED=OFF -DPNG_STATIC=ON -DPNG_PREFIX=prusaslicer_ -DPNG_TESTS=OFF -DPNG_TOOLS=OFF \
     -DPNG_ARM_NEON=off -DPNG_FRAMEWORK=OFF -DZLIB_ROOT="$PREFIX"
}
do_expat() {
  fetch expat https://github.com/libexpat/libexpat/releases/download/R_2_10_0/expat-2.10.0.tar.gz 5466a341f9c692ef7a958a6881311be597f8e1ce345984cf78414f54793dea4c
  cm expat "$SRC/expat" -DEXPAT_SHARED_LIBS=OFF -DEXPAT_BUILD_TOOLS=OFF -DEXPAT_BUILD_EXAMPLES=OFF \
     -DEXPAT_BUILD_TESTS=OFF -DEXPAT_BUILD_DOCS=OFF -DEXPAT_BUILD_PKGCONFIG=OFF
}
do_eigen() {
  fetch eigen https://gitlab.com/libeigen/eigen/-/archive/5.0.1/eigen-5.0.1.zip 0dbb1f9e3aaad66f352c03227d8c983f6f0b49e0b07e71a7300f4abcc01aee12
  cm eigen "$SRC/eigen" -DEIGEN_BUILD_TESTING=OFF -DEIGEN_BUILD_BLAS=OFF -DEIGEN_BUILD_LAPACK=OFF -DBUILD_TESTING=OFF -DEIGEN_BUILD_DOC=OFF
  [ "$TARGET" = wasm ] && python3 "$(dirname "$0")/eigen-neon-wasm.py" "$PREFIX/include/eigen3"
  return 0
}
do_simde() { # wasm only: ARM NEON intrinsics on WebAssembly SIMD, for Eigen's NEON path (header-only)
  fetch simde https://github.com/simd-everywhere/simde/archive/bebc1b9243b5f0ad56ef83b775dc4e2fba6fb236.zip 196680a52b98849dca2e1b8482a7c13009c6f996bca2e82c666da7f31c9a2273
  [ -f "$PREFIX/.done-simde" ] && { echo "skip simde"; return; }
  rm -rf "$PREFIX/include/simde"; cp -R "$SRC/simde/simde" "$PREFIX/include/"
  touch "$PREFIX/.done-simde"; echo "ok simde"
}
do_cereal() {
  fetch cereal https://github.com/USCiLab/cereal/archive/refs/tags/v1.3.0.zip 71642cb54658e98c8f07a0f0d08bf9766f1c3771496936f6014169d3726d9657
  cm cereal "$SRC/cereal" -DJUST_INSTALL_CEREAL=ON -DSKIP_PERFORMANCE_COMPARISON=ON -DBUILD_TESTS=OFF
}
do_tbb() {
  if [ "$TARGET" = wasm ]; then
    # oneTBB 2021.5 (Orca's version) cannot target Emscripten; 2022.2 supports it officially (WASM_Support.md)
    # and keeps the same oneTBB API. Worker stacks: 4 MB like native TBB instead of the 64 kB WASM default.
    fetch tbb2022 https://github.com/uxlfoundation/oneTBB/archive/refs/tags/v2022.2.0.zip 5470ccd4d127c6d680e46fee016531e452dc653d8eb1a40bd78ff087600fa582
    sed -i.bak 's/set(TBB_EMSCRIPTEN_STACK_SIZE 65536)/set(TBB_EMSCRIPTEN_STACK_SIZE 4194304)/' "$SRC/tbb2022/cmake/compilers/Clang.cmake"
    cm tbb "$SRC/tbb2022" -DTBB_TEST=OFF -DTBB_DISABLE_HWLOC_AUTOMATIC_SEARCH=ON -DTBB_STRICT=OFF \
       -DTBBMALLOC_BUILD=ON -DTBBMALLOC_PROXY_BUILD=OFF -DTBB_EXAMPLES=OFF -DCMAKE_CXX_FLAGS="$CFLAGS_EXTRA -Wno-unused-command-line-argument -include algorithm"
    return
  fi
  fetch tbb https://github.com/oneapi-src/oneTBB/archive/refs/tags/v2021.5.0.zip 83ea786c964a384dd72534f9854b419716f412f9d43c0be88d41874763e7bb47
  cm tbb "$SRC/tbb" -DTBB_BUILD_SHARED=OFF -DTBB_TEST=OFF -DTBB_DISABLE_HWLOC_AUTOMATIC_SEARCH=ON \
     -DTBB_ENABLE_IPO=OFF -DTBB_STRICT=OFF -DTBBMALLOC_BUILD=ON -DTBB_EXAMPLES=OFF
}
do_nlopt() {
  fetch nlopt https://github.com/stevengj/nlopt/archive/v2.5.0.tar.gz c6dd7a5701fff8ad5ebb45a3dc8e757e61d52658de3918e38bab233e7fd3b4ae
  cm nlopt "$SRC/nlopt" -DNLOPT_PYTHON=OFF -DNLOPT_OCTAVE=OFF -DNLOPT_MATLAB=OFF -DNLOPT_GUILE=OFF -DNLOPT_SWIG=OFF -DNLOPT_TESTS=OFF
}
do_cgal() { # header-only; GMP is not used (CGAL_DISABLE_GMP in the slicer build)
  fetch cgal https://github.com/CGAL/cgal/releases/download/v6.2.1/CGAL-6.2.1.zip eebd737d9b7f0199647ba5c1f9f6c7a3d0651aacef9c2fd4dedc52da6c25edbe
  [ -f "$PREFIX/.done-cgal" ] && { echo "skip cgal"; return; }
  mkdir -p "$PREFIX/include"; cp -R "$SRC/cgal/include/CGAL" "$PREFIX/include/"
  touch "$PREFIX/.done-cgal"; echo "ok cgal"
}
do_libnoise() { # used by fuzzy skin (Feature/FuzzySkin)
  fetch libnoise https://github.com/SoftFever/Orca-deps-libnoise/archive/refs/tags/1.0.zip 96ffd6cc47898dd8147aab53d7d1b1911b507d9dbaecd5613ca2649468afd8b6
  cm libnoise "$SRC/libnoise"
}
do_boost() {
  fetch boost https://github.com/boostorg/boost/releases/download/boost-1.84.0/boost-1.84.0.tar.gz 4d27e9efed0f6f152dc28db6430b9d3dfb40c0345da7342eaa5a987dde57bd95
  cmake -DSOURCE_DIR="$SRC/boost" -P "$(dirname "$0")/fix_locale_source_group.cmake"
  local libs="system;filesystem;thread;log;locale;regex;chrono;atomic;date_time;iostreams;program_options;nowide"
  libs+=";algorithm;spirit;geometry;property_tree;format;uuid;polygon;container;preprocessor;optional;lexical_cast"
  libs+=";multiprecision;phoenix;utility;container_hash;range;foreach;variant;predef;config;rational;pool;multi_array"
  libs+=";beast;property_map;functional;dll;core;assign;assert;throw_exception;static_assert;smart_ptr;random;math"
  libs+=";interprocess;iterator;numeric/interval;numeric/conversion;fusion;crc;bind;bimap;integer;type_traits;mpl;tokenizer;asio;bimap;heap;graph;dynamic_bitset;endian"
  local extra=()
  # wasm: no assembler fcontext (Boost.Context is only pulled in by asio, never called) and no syslog
  [ "$TARGET" = wasm ] && extra=(-DBOOST_CONTEXT_IMPLEMENTATION=ucontext -DBOOST_LOG_WITHOUT_SYSLOG=ON)
  cm boost "$SRC/boost" "${extra[@]}" -DBOOST_INCLUDE_LIBRARIES="$libs" -DBOOST_LOCALE_ENABLE_ICU=OFF -DBOOST_LOCALE_ENABLE_ICONV=OFF \
     -DBOOST_IOSTREAMS_ENABLE_BZIP2=OFF -DBOOST_IOSTREAMS_ENABLE_ZSTD=OFF -DBOOST_IOSTREAMS_ENABLE_LZMA=OFF \
     -DBOOST_IOSTREAMS_ENABLE_ZLIB=OFF -DBUILD_TESTING=OFF
}

DEFAULT="zlib png expat eigen cereal tbb nlopt boost cgal libnoise"
[ "$TARGET" = wasm ] && DEFAULT="$DEFAULT simde"
PKGS=${*:-$DEFAULT}
for p in $PKGS; do "do_$p"; done
echo "deps $TARGET done"
