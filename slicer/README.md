# Mini-Slicer

The compute core of **OrcaSlicer 2.5.3** (tag `v2.5.3`, https://github.com/SoftFever/OrcaSlicer), trimmed to what the
Mini-Slicer needs: slice an STL and write G-code that matches the one from Orca 2.5.3 line by line.
It belongs to the Print Bridge only (the STL Viewer with slicing) and is built into it as WebAssembly
(“Hier slicen” / “Slice here”). The STL Viewer stays the independent base without a slicer.

## License and origin

OrcaSlicer is licensed under the **GNU Affero General Public License 3.0**; the Mini-Slicer adopts it
(`LICENSE.txt`). Everything under `orca/` comes from the Orca 2.5.3 source; files that are not needed were left out.
Changed in December 2026 are only two files, each place marked with `MINISLICER`:
`src/libslic3r/Format/STEP.hpp` (declarations only, no OpenCASCADE) and `src/libslic3r/GCode/Thumbnails.cpp`
(no JPEG thumbnails). In `src/libslic3r/ExPolygon.cpp` only the line endings differ.
To check: `diff -rq --strip-trailing-cr` against a checkout of tag `v2.5.3`.

## Layout

| Folder / file | Content |
|---|---|
| `orca/src/libslic3r/` | the Orca core, only the files that are built or included |
| `orca/deps_src/` | libraries bundled with Orca (Clipper2, admesh, libnest2d, qhull, libigl, …) |
| `libslic3r-sources.cmake` | list of the core files that are built |
| `stubs/` | replacements for removed dependencies (MD5 instead of OpenSSL, import formats without a library) |
| `cli/minislicer.cpp` | command-line program: load a model, place it on the bed, slice, write G-code |
| `cli/cli_config.cpp` | assembly of the settings as in Orca's command line (`CLI::run`), also for several filaments and heads |
| `cli/plate.cpp` | parts and prime tower on the plate, as in Orca's command line and `PartPlate.cpp` |
| `deps/build-deps.sh` | builds the third-party libraries (versions as in Orca 2.5.3) for `native` or `wasm` |
| `profiles/` | list of the bundled profiles; `make-bundle.py` turns it into the small profile bundle; `multi.json` (written by `gen-multi.py`): the printers with several heads |
| `mathlib/` | correctly rounded math functions (CORE-MATH, MIT), so that Mac and WebAssembly compute the same |
| `wasm/fma-launcher.py` | compiler wrapper for WebAssembly: FMA as on arm64 (see below) |
| `stubs/wasm`, `stubs/wasm-neon` | WebAssembly only: Boost.Interval without rounding control, NEON instructions for Eigen via SIMDe |
| `web/` | browser part: `minislicer-client.js` (API), `slicer-settings.js` (the phone settings → Orca), test page, test server |
| `build-native.sh`, `build-wasm.sh`, `build-errors.sh` | builds on the Mac, error summary |

## What is missing compared with Orca

Removed are the user interface, networking, STEP/OCCT, OpenCV, Assimp, Draco, CGAL booleans/mcut, OpenVDB, SLA,
textures, engraving, cutting tools, JPEG thumbnails and OpenSSL. In the Orca code itself only two
files are changed, both marked `MINISLICER`:

- `Format/STEP.hpp`: without OpenCASCADE only the declarations that `Model.cpp` needs remain.
- `GCode/Thumbnails.cpp`: JPEG thumbnails switched off (the CORE One uses PNG/QOI).

The computation logic is unchanged. CGAL stays (headers only) for Arachne's Voronoi check, without GMP.
libnoise stays for Fuzzy Skin.

## Building (Mac)

```
bash deps/build-deps.sh native      # once, ~2 min, into ~/Projekte/tools/deps/native
bash build-native.sh                # build/native/minislicer
```

Without the Eigen change, with TBB 2021.5 as in Orca. The math functions come from `mathlib/` natively as well
(Apple's library rounds the same way for all test parts; the result stays bit-identical with Orca).

## Building (WebAssembly)

```
bash deps/build-deps.sh wasm        # once, ~1 min, into ~/Projekte/tools/deps/wasm
bash build-wasm.sh                  # build/wasm/minislicer.js + minislicer.wasm (~2.5 min)
bash web/package.sh                 # build/web: module, client, profiles (72 KB), test page, test parts
python3 web/serve.py build/web 8766 # test server with COOP/COEP headers: http://127.0.0.1:8766/test.html
bash web/install-app.sh             # into the app: ../vendor/slicer/ and ../sw-slicer.js
```

Afterwards, in the stl-viewer repository, `./publish-print-bridge.sh ../print-bridge`, and here `bash web/app-test.sh`
(app test: service worker, slicing like Orca, thumbnails, preview, sending, offline). The user interface (the sheet
“Slicen” with “Hier slicen” and “Am Server slicen”, preview, sending) lives there in `src/slice-local.js` and
`src/gcode-preview.js` and goes only into the Print Bridge build. `CMake -DMINISLICER_PROFILING=ON` keeps the
function names (debugging, +4.5 MB).

WebAssembly decisions, all with the goal “the same G-code as Orca on the Mac”:

- **Memory64** (`-sMEMORY64`): `size_t` and `long` are 64 bit as on the Mac. With 32 bit, Arachne crashed
  (`toolpath_locations.size() - 1` on an empty list) – Orca is only tested on 64-bit systems.
- **FMA as on arm64:** on the Mac, Clang fuses `a*b+c` into one FMA instruction. `wasm/fma-launcher.py`
  compiles every file to LLVM IR and replaces these places with Relaxed SIMD `relaxed_madd`
  (fused on ARM and on x86 with FMA3). Needs Chrome with Relaxed SIMD (since 114).
- **Eigen through NEON:** on the Mac, Eigen computes with NEON packets. `deps/eigen-neon-wasm.py` makes the
  WebAssembly copy of Eigen take the same path (`MINISLICER_EIGEN_NEON`); the NEON instructions come from
  SIMDe, FMA instructions from `stubs/wasm-neon/arm_neon.h`.
- **Horizontal sums as on arm64:** SIMDe's `vaddvq_f64`/`vaddvq_f32`/`vaddv_f32` start at +0.0 and add lane by lane;
  that turns a sum of -0 into +0 and sums four lanes in another order. `stubs/wasm-neon/arm_neon.h` replaces them
  with the pairwise sums of arm64 (`faddp`). The sign of zero decides Orca's `angle()` (atan2 of a -0 dot product is
  pi, of +0 it is 0): curvature at perimeter start points, curled overhangs, overhang speeds and layer times. Since this
  fix (21.12.2026) native and WebAssembly give bit-identical G-code in all test cases (except random fuzzy skin).
- **Diagnosis:** `minislicer --dump FILE` writes layers, lslices, curled lines and all extrusions (width, flow,
  overhang degree, points; floats as hex) after `Print::process()`; `diff` of a native and a WebAssembly dump shows
  the first differing stage. `web/run-node.mjs` copies the file back from the module.
- **oneTBB 2022.2** instead of 2021.5 (2021.5 does not know Emscripten; same interface, verified natively:
  same G-code), **mimalloc** as the allocator (dlmalloc slows down many threads),
  **CGAL_ALWAYS_ROUND_TO_NEAREST** (WebAssembly has no rounding control).
- Threads: the module is loaded by the page, `minislicer_start()` computes on its own thread,
  TBB on further web workers. The page needs cross-origin isolation (COOP/COEP).

## Usage

```
minislicer --printer "Prusa CORE One 0.4 nozzle.json" --process "0.20mm STRUCTURAL @CORE One 0.4.json" \
           --filament "Generic PLA @Prusa CORE One.json" \
           --set layer_height=0.16 --set wall_loops=2 --set sparse_infill_density=15% \
           -o out.gcode model.stl
```

Printers that Orca 2.5.3 lacks are in `profiles/extra/<vendor>/machine/`. So far that is the MK3.9S: in Prusa's own
profiles it equals the MK4S except for the model check in the start G-code, so it inherits from Orca's MK4S. The Orca
server reads the same folder. The Voron 0 uses Orca's Voron profiles (start macros `PRINT_START` / `PRINT_END`).

The profile files are Orca's system profiles (`resources/profiles/Prusa/...`); their inheritance is resolved from the
profile folder next to them, exactly as in Orca. `--set` corresponds to one setting on Orca's command line.
Further switches: `--threads N` (runs in a TBB arena of that size), `--loglevel N`,
`--thumbnails DIR` (thumbnails for the printer display: raw RGBA images `DIR/<W>x<H>.rgba`, rows from bottom to
top; Orca's own code writes them as QOI/PNG, sizes as in the printer profile),
`--config-from-gcode FILE` (test: take Orca's settings from a G-code file).

In the browser (`web/minislicer-client.js`):

```js
import { slice, cancelSlice } from './minislicer-client.js';
const r = await slice({ stl, name: 'part.stl', settings: { filament: 'Generic PETG', infill: 25 },
                        thumbnails: [{ w, h, rgba }],             // optional, rows from the bottom
                        onProgress: (percent, text) => ... });   // r.gcode, r.stats, r.seconds
```

## Checking

`~/Projekte/slicer-tests/scripts/mini.sh` slices the six test parts and compares them with the reference G-code
from Orca 2.5.3 (`compare.py`: moves, file without the settings block, whole file; `cfgdiff.py`:
settings block). With `--app` it works like the app: system process plus the phone settings as `--set`.
WebAssembly in Node: `B="node web/run-node.mjs --mount build/profiles" PROF=build/profiles OUT=wasm mini.sh --app`.

Filament overrides in test cases: Orca's command line does not take filament settings (fan speeds etc.) from the
process file. `tests/reference.sh` therefore flattens the filament preset with the overrides it owns
(`flatten.py --only-existing`) into `cfg/filament.json` and loads that with `--load-filaments`; `mini.sh` uses the
same file. Cases `s2-fan-max` and `s2-fan-first` now match the reference (native and WebAssembly, 0 deviating lines).
