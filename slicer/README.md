# Mini-Slicer

Rechenkern von **OrcaSlicer 2.5.3** (Tag `v2.5.3`, https://github.com/SoftFever/OrcaSlicer), abgespeckt auf das,
was der Mini-Slicer braucht: eine STL slicen und G-Code schreiben, der Zeile für Zeile dem von Orca 2.5.3 entspricht.
Er gehört nur zur Print Bridge (STL Viewer mit Slicing-Funktion) und wird später als WebAssembly dort eingebaut
(„Hier slicen“). Der STL Viewer bleibt die eigenständige Basis ohne Slicer.

## Lizenz und Herkunft

OrcaSlicer steht unter der **GNU Affero General Public License 3.0**; der Mini-Slicer übernimmt sie
(`LICENSE.txt`). Alles unter `orca/` stammt aus dem Orca-Quellcode 2.5.3; der erste Commit
„slicer: import OrcaSlicer 2.5.3 sources … unchanged“ enthält die Dateien unverändert, alle späteren
Änderungen sind in der Git-Geschichte nachvollziehbar.

## Aufbau

| Ordner / Datei | Inhalt |
|---|---|
| `orca/src/libslic3r/` | Orca-Kern, nur die Dateien, die gebaut oder eingebunden werden |
| `orca/deps_src/` | mitgelieferte Bibliotheken aus Orca (Clipper2, admesh, libnest2d, qhull, libigl, …) |
| `libslic3r-sources.cmake` | Liste der gebauten Kern-Dateien |
| `stubs/` | Ersatz für entfernte Abhängigkeiten (MD5 statt OpenSSL, Import-Formate ohne Bibliothek) |
| `cli/minislicer.cpp` | Kommandozeilen-Programm: Modell laden, auf dem Bett platzieren, slicen, G-Code schreiben |
| `cli/cli_config.cpp` | Zusammenbau der Einstellungen wie in Orcas Kommandozeile (`CLI::run`) |
| `deps/build-deps.sh` | baut die Fremdbibliotheken (Versionen wie Orca 2.5.3) für `native` oder `wasm` |
| `profiles/` | Liste der mitgelieferten Profile (CORE One), `make-bundle.py` erzeugt daraus das kleine Profilpaket |
| `mathlib/` | korrekt gerundete Mathefunktionen (CORE-MATH, MIT), damit Mac und WebAssembly gleich rechnen |
| `wasm/fma-launcher.py` | Compiler-Vorschalter für WebAssembly: FMA wie auf arm64 (siehe unten) |
| `stubs/wasm`, `stubs/wasm-neon` | nur WebAssembly: Boost.Interval ohne Rundungssteuerung, NEON-Befehle für Eigen über SIMDe |
| `web/` | Browser-Teil: `minislicer-client.js` (API), `slicer-settings.js` (acht Handy-Einstellungen → Orca), Testseite, Testserver |
| `build-native.sh`, `build-wasm.sh`, `build-errors.sh` | Builds auf dem Mac, Fehlerübersicht |

## Was gegenüber Orca fehlt

Entfernt sind Oberfläche, Netzwerk, STEP/OCCT, OpenCV, Assimp, Draco, CGAL-Booleans/mcut, OpenVDB, SLA,
Texturen, Gravur, Schnitt-Werkzeuge, JPEG-Vorschaubilder und OpenSSL. Im Orca-Code selbst sind nur zwei
Dateien geändert, beide mit `MINISLICER` markiert:

- `Format/STEP.hpp`: ohne OpenCASCADE bleiben nur die Deklarationen, die `Model.cpp` braucht.
- `GCode/Thumbnails.cpp`: JPEG-Vorschaubilder abgeschaltet (der CORE One nutzt PNG/QOI).

Die Rechenlogik ist unverändert. CGAL bleibt (nur Header) für die Voronoi-Prüfung von Arachne, ohne GMP.
libnoise bleibt für Fuzzy Skin.

## Bauen (Mac)

```
bash deps/build-deps.sh native      # einmalig, ~2 min, nach ~/Projekte/tools/deps/native
bash build-native.sh                # build/native/minislicer
```

Ohne Eigen-Änderung, mit TBB 2021.5 wie Orca. Die Mathefunktionen kommen auch nativ aus `mathlib/`
(Apples Bibliothek rundet bei allen Testteilen genauso; das Ergebnis bleibt bitgleich mit Orca).

## Bauen (WebAssembly)

```
bash deps/build-deps.sh wasm        # einmalig, ~1 min, nach ~/Projekte/tools/deps/wasm
bash build-wasm.sh                  # build/wasm/minislicer.js + minislicer.wasm (~2,5 min)
bash web/package.sh                 # build/web: Modul, Client, Profile (72 KB), Testseite, Testteile
python3 web/serve.py build/web 8766 # Testserver mit COOP/COEP-Kopfzeilen: http://127.0.0.1:8766/test.html
bash web/install-app.sh             # in die App: ../vendor/slicer/ und ../sw-slicer.js
```

Danach im Repo stl-viewer `./publish-print-bridge.sh ../print-bridge` und hier `bash web/app-test.sh`
(App-Test: Service Worker, Slicen wie Orca, Vorschaubilder, Vorschau, Senden, offline). Die Oberfläche (Menü „Slicen“
mit „Hier slicen“ und „Am Mac slicen“, Vorschau, Senden) liegt dort in `src/slice-local.js` und `src/gcode-preview.js` und kommt nur in den
Print-Bridge-Build. `CMake -DMINISLICER_PROFILING=ON` behält die Funktionsnamen (Fehlersuche, +4,5 MB).

Festlegungen für WebAssembly, alle mit dem Ziel „gleicher G-Code wie Orca auf dem Mac“:

- **Memory64** (`-sMEMORY64`): `size_t` und `long` sind 64 Bit wie am Mac. Mit 32 Bit stürzte Arachne ab
  (`toolpath_locations.size() - 1` bei leerer Liste) – Orca ist nur auf 64-Bit-Systemen getestet.
- **FMA wie arm64:** Clang fasst `a*b+c` am Mac zu einem FMA-Befehl zusammen. `wasm/fma-launcher.py`
  übersetzt jede Datei zu LLVM-IR und ersetzt diese Stellen durch Relaxed SIMD `relaxed_madd`
  (auf ARM und x86 mit FMA3 fused). Braucht Chrome mit Relaxed SIMD (seit 114).
- **Eigen über NEON:** Am Mac rechnet Eigen mit NEON-Paketen. `deps/eigen-neon-wasm.py` lässt die
  WebAssembly-Kopie von Eigen denselben Weg nehmen (`MINISLICER_EIGEN_NEON`), die NEON-Befehle kommen
  aus SIMDe, FMA-Befehle aus `stubs/wasm-neon/arm_neon.h`.
- **oneTBB 2022.2** statt 2021.5 (2021.5 kennt Emscripten nicht; gleiche Schnittstelle, nativ geprüft:
  gleicher G-Code), **mimalloc** als Speicherverwalter (dlmalloc bremst viele Threads aus),
  **CGAL_ALWAYS_ROUND_TO_NEAREST** (WebAssembly hat keine Rundungssteuerung).
- Threads: das Modul wird von der Seite geladen, `minislicer_start()` rechnet auf eigenem Thread,
  TBB auf weiteren Web Workern. Die Seite braucht Cross-Origin-Isolation (COOP/COEP).

## Aufruf

```
minislicer --printer "Prusa CORE One 0.4 nozzle.json" --process "0.20mm STRUCTURAL @CORE One 0.4.json" \
           --filament "Generic PLA @Prusa CORE One.json" \
           --set layer_height=0.16 --set wall_loops=2 --set sparse_infill_density=15% \
           -o out.gcode modell.stl
```

Die Profil-Dateien sind Orcas Systemprofile (`resources/profiles/Prusa/...`); ihre Vererbung wird aus dem
Profilordner daneben aufgelöst, genau wie in Orca. `--set` entspricht einer Einstellung auf Orcas
Kommandozeile. Weitere Schalter: `--threads N` (läuft in einer TBB-Arena dieser Größe), `--loglevel N`,
`--thumbnails DIR` (Vorschaubilder fürs Druckerdisplay: rohe RGBA-Bilder `DIR/<B>x<H>.rgba`, Zeilen von
unten nach oben; Orcas eigener Code schreibt sie als QOI/PNG, Größen laut Druckerprofil),
`--config-from-gcode DATEI` (Test: Orcas Einstellungen aus einem G-Code übernehmen).

Im Browser (`web/minislicer-client.js`):

```js
import { slice, cancelSlice } from './minislicer-client.js';
const r = await slice({ stl, name: 'teil.stl', settings: { filament: 'Generic PETG', infill: 25 },
                        thumbnails: [{ w, h, rgba }],             // optional, Zeilen von unten
                        onProgress: (prozent, text) => ... });   // r.gcode, r.stats, r.seconds
```

## Prüfen

`~/Projekte/slicer-tests/scripts/mini.sh` slict die sechs Testteile und vergleicht mit den Referenz-G-Codes
von Orca 2.5.3 (`compare.py`: Bewegungen, Datei ohne Einstellungsblock, ganze Datei; `cfgdiff.py`:
Einstellungsblock). Mit `--app` wie die App: Systemprozess plus Handy-Einstellungen als `--set`.
WebAssembly in Node: `B="node web/run-node.mjs --mount build/profiles" PROF=build/profiles OUT=wasm mini.sh --app`.
