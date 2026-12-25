# Core inventory: OrcaSlicer 2.5.3 vs. Mini-Slicer kernel

Status 2026-12-20. Method: static comparison of `src/libslic3r` (Orca) with the kernel, plus the smoke suite in `tests/`.
Legend: **same** = present and compared in tests · **missing** = file not in kernel, on purpose · **no effect** = setting exists but does nothing in the kernel · **deviates** = measurably different.

| Function | Orca | Kernel | Test | Note |
|---|---|---|---|---|
| FFF slicing, perimeters (Arachne), infill, top/bottom | yes | yes | suite (cube20, benchy, boxhex …) | same, 0 deviating lines |
| Support (normal, tree, organic) | yes | yes | benchy-organic, bunny-organic, clip-adaptive | same (bunny: 1 line within tolerance) |
| Gyroid and other infills | yes | yes | benchy-gyroid | same |
| Spiral vase, ironing | yes | yes | cube20-spiral, cube20-ironing | same |
| Seam position | yes | yes | benchy-seam | same |
| Fuzzy skin | yes | yes | benchy-fuzzy | random: Orca itself differs between runs, only key figures comparable |
| Infill patterns (16), densities, wall generators, layer heights, shells | yes | yes | s2-inf-*, s2-dens-*, s2-wall-*, s2-layer-*, s2-shell-* | same |
| Supports: normal, snug, tree slim/strong/hybrid, organic, thresholds, interface, honeycomb, raft | yes | yes | s2-sup-*, s2-raft | same |
| Bridges, overhang handling and fan, brim (outer, inner, both), skirt | yes | yes | s2-bridge-*, s2-overhang-*, s2-brim-* | same |
| Brim type auto (`auto_brim`) | yes | yes | s2-brim-auto | same since the front end fills Orca's brim tables (as `OrcaSlicer.cpp` does) |
| Retraction, z-hop, wipe, fan, speeds, accelerations, seam, line widths, compensation | yes | yes | s2-retr-*, s2-fan-*, s2-speed-*, s2-seam-*, … | same |
| Time and filament estimate | yes | yes | all cases (key figures) | same within 1 % |
| Arc fitting (G2/G3) | yes | yes | s2-arc | same: 1708 arcs in both; `Geometry/ArcWelder.cpp` is missing as a file, but the function is present elsewhere |
| `GCodeStatistics` | yes | missing | – | not needed, the app reads the G-code comments |
| SLA / resin (28 of 34 SLA files, 69 config keys: pad_*, hollowing_*, exposure_*, display_*, support_pillar_* …) | yes | missing | – | out of scope (FFF printers only); all 69 unused keys are SLA |
| CAD, CSG mesh, TextureBake, TextureToColor, Measure, Emboss, CutSurface, Orient, MeshBoolean, OpenVDB | yes | missing | – | editor functions, not slicing |
| Importers (STEP, 3MF/Assimp, SL1, SVG, DRC, ModelIO) | yes | missing | – | the app loads STL only |
| FlushVolCalc | yes | yes (since v29) | – | flush volumes between the filaments of a printer with several heads |
| Zipper, Timer, TryCatchSignal, ExtrusionSimulator | yes | missing | – | not needed for slicing |

Numbers: Orca `libslic3r` 609 files, kernel 439 (170 missing, groups above); all 186 `.cpp` files of the kernel are in `libslic3r-sources.cmake`.
Of 999 PrintConfig keys, 889 are used in Orca and 820 in the kernel; the 69 only Orca uses are exactly the SLA keys. No FFF setting is lost by this static view.

WebAssembly (2026-12-20): all 15 cases of stage 1 run natively and as WebAssembly (Node, emsdk 7.0.5) against Orca 2.5.3: 30 runs, 0 failures; WASM differs from native only in a few lines at the 5th decimal (E 0.00001, X/Y 0.001).

Memory (stage 2 follow-up): peak memory 1.5 GB at 1 M triangles, 2.1 GB at 2 M, 3.6 GB at 4 M; the app warns before slicing (see `INTERFACE.md`).

Limits: the static view does not prove equal behaviour. Equal behaviour is shown per setting by the test suite (`tests/suite.py`); stage 3 will run one case per setting group.
