# Print Bridge

Der **STL Viewer** mit zusätzlichem Knopf **Drucken** – nur für mich und meine Drucker:
Modell auf dem Handy öffnen, ansehen, prüfen, ausrichten – dann auf dem eigenen Mac mit
**OrcaSlicer** slicen und den G-Code direkt an den Drucker schicken. Ohne Cloud, ohne Portfreigabe.

```
Handy (Print Bridge)  ──HTTPS, Heimnetz/WireGuard──▶  Mac (Dienst + OrcaSlicer-CLI)
                                                        ├─ PrusaLink ─▶ CORE One, MINI
                                                        └─ Moonraker ─▶ Snapmaker U1, Voron 0
```

## Inhalt

- **App** (`index.html`, `app.js`, `sw.js`, `manifest.webmanifest`, `vendor/`): wird aus dem
  Quellcode im Repo [stl-viewer](https://github.com/Koffeekooker/stl-viewer) gebaut
  (`./publish-print-bridge.sh ../print-bridge`). **Hier nicht von Hand ändern** – Änderungen
  gehören nach stl-viewer, damit beide Apps gleich bleiben.
- **Eigene Teile**: `icons/` (anderes App-Symbol) und `server/` – der Dienst für den Mac.
  Einrichtung: [`server/LIESMICH.md`](server/LIESMICH.md).
