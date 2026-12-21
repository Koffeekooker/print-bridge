# Roadmap for Orca updates

The kernel stays at **Orca 2.5.3** until the suite is complete (stages 1 and 2 done, natively and as WebAssembly; stage 3 open). Orca 2.5.4 is the first exercise, not a goal in itself.

## Procedure per new Orca version
1. Install the new OrcaSlicer.app; the suite report prints both versions (Orca installed, kernel base from `minislicer --version`) and warns if they differ.
2. Run `tests/suite.py --refresh`: references are regenerated with the new Orca, the old kernel is compared against them. Deviations show what the update changes.
3. In a separate branch: diff `src/libslic3r` old tag vs. new tag, restricted to the 439 kernel files; apply the changes; re-apply the patches listed under "Changes to Orca's sources" below.
4. Build native and WASM, run `suite.py --wasm`; deviations must be zero or explained in `tests/expect.txt`.
5. Update `CORE-INVENTORY.md`, the version in `slicer/orca/version.inc`, and the profile set. Only then bump the app.

## Changes to Orca's sources
The kernel takes `src/libslic3r` of the Orca tag unchanged, apart from these two patches. Both are marked `MINISLICER` and only active when that macro is defined, so they can be carried over as a small diff:

| File | Change | Why |
|---|---|---|
| `Format/STEP.hpp` | declarations only, `Step` class that always fails | no OpenCASCADE in the kernel |
| `GCode/Thumbnails.cpp` | JPEG thumbnails return nothing | no libjpeg in the kernel |

Line endings may differ (Orca ships some files with CRLF); compare with `diff --strip-trailing-cr`. Everything else the kernel needs is added from outside: `stubs/` (stand-ins for left-out libraries), `mathlib/` (identical maths on every platform), `cli/minislicer.cpp` (front end). Rule: new kernel needs go into these folders, never into Orca's files.

## What the front end must mirror from Orca
`cli/minislicer.cpp` replaces Orca's front end `src/OrcaSlicer.cpp`, so on every update check there whether the slicing path changed. Today the front end copies:
- the config merge for printer, process and filament plus `--set` (`cli_config.cpp`, from Orca's CLI),
- `Model::setExtruderParams` and `Model::setPrintSpeedTable` before slicing (Orca: "update information for brim"; without them `auto_brim` was about 11.7 mm narrower per side),
- placing the object on the bed with its bounding box centred.

Search in the new `OrcaSlicer.cpp` for calls of static `Model::`/`Print::` setters between `apply` and `process`; each new one must be copied.

## Cadence
Look at new Orca releases monthly; update only for fixes or features the printers need. Never update right before a print-critical change.

## Open
- Stage 3: almost every setting changed once, generated from the settings list.
