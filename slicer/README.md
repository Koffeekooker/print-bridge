# Mini-Slicer

Rechenkern von **OrcaSlicer 2.5.3** (Tag `v2.5.3`, https://github.com/SoftFever/OrcaSlicer), abgespeckt auf das,
was der Mini-Slicer braucht: eine STL slicen und G-Code schreiben, der Zeile für Zeile dem von Orca 2.5.3 entspricht.
Er gehört nur zur Print Bridge (STL Viewer mit Slicing-Funktion) und wird später als WebAssembly dort eingebaut
(„Hier rechnen“). Der STL Viewer bleibt die eigenständige Basis ohne Slicer.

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
| `profiles/` | Liste der mitgelieferten Profile (CORE One) |
| `build-native.sh`, `build-errors.sh` | nativer Build auf dem Mac, Fehlerübersicht |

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

## Aufruf

```
minislicer --printer "Prusa CORE One 0.4 nozzle.json" --process "0.20mm STRUCTURAL @CORE One 0.4.json" \
           --filament "Generic PLA @Prusa CORE One.json" \
           --set layer_height=0.16 --set wall_loops=2 --set sparse_infill_density=15% \
           -o out.gcode modell.stl
```

Die Profil-Dateien sind Orcas Systemprofile (`resources/profiles/Prusa/...`); ihre Vererbung wird aus dem
Profilordner daneben aufgelöst, genau wie in Orca. `--set` entspricht einer Einstellung auf Orcas
Kommandozeile. Weitere Schalter: `--threads N`, `--loglevel N`, `--config-from-gcode DATEI` (Test: Orcas
Einstellungen aus einem G-Code übernehmen).

## Prüfen

`~/Projekte/slicer-tests/scripts/mini.sh` slict die sechs Testteile und vergleicht mit den Referenz-G-Codes
von Orca 2.5.3 (`compare.py`: Bewegungen, Datei ohne Einstellungsblock, ganze Datei; `cfgdiff.py`:
Einstellungsblock). Mit `--app` wie die App: Systemprozess plus Handy-Einstellungen als `--set`.
