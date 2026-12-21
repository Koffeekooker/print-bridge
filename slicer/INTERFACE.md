# Interface of the Mini-Slicer kernel

The kernel is the OrcaSlicer 2.5.3 core (`libslic3r`, trimmed) with a small front end (`cli/minislicer.cpp`).
It exists in two builds with the same arguments and the same G-code:

- **native** command line program `minislicer` (macOS, Linux; also a candidate for a small server),
- **WebAssembly** module `minislicer.js` + `minislicer.wasm` (browser and Node), wrapped by `web/minislicer-client.js`.

Check the version of the sources: `minislicer --version` prints `minislicer 2.5.3 (OrcaSlicer core)`.

## What goes in, what comes out

| In | Out |
|---|---|
| one binary STL (one object, placed on the bed with its bounding box centred) | G-code file |
| printer, process and filament profile as JSON (Orca system profiles) | Orca's usual settings block and statistics comments at the end of the G-code |
| `key=value` overrides (Orca parameter names) | optional thumbnails inside the G-code (from raw RGBA files) |

The kernel contains no network code (no curl, HTTP or network agent in its sources) and opens no connection. Orca's logic is unchanged; the same inputs give the same G-code as OrcaSlicer 2.5.3
within the tolerance of `tests/tolerance.py` (see `tests/` and `CORE-INVENTORY.md`).

## Command line

```
minislicer --version
minislicer --printer P.json --process Q.json --filament F.json
           [--set key=value ...] [--threads N] [--thumbnails DIR] [--loglevel N]
           -o OUT.gcode MODEL.stl
minislicer --config-from-gcode FILE.gcode -o OUT.gcode MODEL.stl     (test mode: the final settings of an Orca G-code)
```

- `--set` can be given many times and is applied last, after the three profiles. Values use Orca's names, for example
  `sparse_infill_pattern=gyroid`, `enable_support=1`, `brim_type=outer_only`. An unknown name or value ends with `error: Invalid value …`.
- `--threads N` limits the worker threads (0 = all).
- `--thumbnails DIR`: files named `<width>x<height>.rgba` (raw RGBA, rows bottom-up); one picture per file goes into the G-code.
- Progress goes to stderr as `<percent>% <text>`; the last line is `done in <seconds> s`.

Exit codes: `0` ready, `1` error (message `error: …` on stderr), `2` wrong arguments (usage text), `3` canceled.

Profiles are the JSON files of OrcaSlicer's `resources/profiles` after flattening `inherits`; `slicer/web` builds the bundle
(`vendor/slicer/profiles.json`) that the app uses.

## WebAssembly module (browser, Node)

`createMiniSlicer({ onProgress(percent, text), onDone(rc), print(line), printErr(line) })` returns the module `M`
(Memory64, so pointers are 64 bit). Files go in and out through `M.FS` (Emscripten file system). A job is started with
`M._minislicer_start(argc, argv)` (the arguments as for the command line, as UTF-8 strings in the module's memory)
and ends with `onDone(rc)`; `M._minislicer_cancel()` stops it (`rc` 3). One job at a time.

`web/minislicer-client.js` hides this behind two functions:

```js
const r = await slice({ stl, name, settings, thumbnails, threads, onProgress });
// stl: ArrayBuffer of a binary STL; name: file name (Orca labels the object with it)
// settings: the phone settings, see slicer-settings.js (printer, process, filament, walls, infill, pattern, brim, supports, …)
// thumbnails: [{ w, h, rgba }]; onProgress(percent, text)
// r = { gcode: Uint8Array, stats: { time, filamentMm, filamentG, layers, bedFirst, bedOther, nozzleFirst, nozzleOther }, seconds }
cancelSlice();   // the running slice() rejects with an error that has .canceled = true
```

`slicer-settings.js` maps the phone settings to the profile names and `--set` list (`presetNames`, `orcaSettings`) and reads the
statistics from the end of the G-code (`parseStats`). The browser needs `crossOriginIsolated` (threads), Memory64 and Relaxed SIMD
(Chrome 133 or newer); see `selbsttest/` for a test on a device.

## Memory

Peak memory measured with the WebAssembly build (20 Dec 2026): 1.0 M triangles 1.5 GB, 2.0 M 2.1 GB, 4.0 M 3.6 GB
(about 0.9 GB + 0.68 GB per million triangles). Supports and fine layers add to it. The app warns before slicing when
the estimate exceeds 45 % of `navigator.deviceMemory` (`src/mem-warning.js` in the STL Viewer repository).

## Limits

- One object per job, STL only, FFF printers only (no resin, no multi-material; see `CORE-INVENTORY.md` for what is missing).
- Known differences from OrcaSlicer 2.5.3: `tests/expect.txt` (fuzzy skin is random in Orca itself; rounding in
  support paths in the WebAssembly build).
- License: OrcaSlicer is AGPL-3.0; whoever publishes the kernel passes on the licence and the source.
