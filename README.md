# Print Bridge

Selbstgebautes „EasyPrint“: Modelle vom Handy auf dem eigenen Mac mit **OrcaSlicer** slicen
und den G-Code direkt an die eigenen Drucker schicken – ohne Cloud, ohne Portfreigabe.

```
Handy (App Print Bridge)  ──HTTPS, Heimnetz/WireGuard──▶  Mac (Dienst + OrcaSlicer-CLI)
                                                            ├─ PrusaLink ─▶ CORE One, MINI
                                                            └─ Moonraker ─▶ Snapmaker U1, Voron 0
```

## Teile

- **Handy-App** (dieser Ordner, GitHub Pages): STL/3MF/OBJ öffnen oder per „Teilen“ empfangen,
  auf dem Bett des gewählten Druckers ansehen, ausrichten (90°-Schritte, Fläche aufs Bett),
  Drucker/Prozess/Filament wählen, Stützen/Brim/Infill/Wände, slicen, hochladen oder drucken.
- **Mac-Dienst** (`server/`): Python (FastAPI), liest die Orca-Profile, ruft die Orca-Kommandozeile
  auf und lädt per PrusaLink bzw. Moonraker hoch. Einrichtung: [`server/LIESMICH.md`](server/LIESMICH.md).

## Aufbau

- `index.html` – Oberfläche
- `src/main.js` – Logik (kommentiert), wird mit three.js zu `app.js` gebündelt
- `sw.js`, `manifest.webmanifest`, `icons/` – installierbare App, offline, Teilen-Ziel
- `server/` – Dienst für den Mac

## Ändern & bauen

```
npm install
./build.sh          # erzeugt app.js
```
Nach Änderungen an den App-Dateien in `sw.js` die Konstante `VERSION` hochzählen.
