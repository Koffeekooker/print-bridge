# Print Bridge

Der **STL Viewer** mit zusätzlichem Knopf **Slicen** – nur für mich und meine Drucker:
Modell auf dem Handy öffnen, ansehen, prüfen, ausrichten – dann slicen und den G-Code
direkt an den Drucker schicken. Ohne Cloud, ohne Portfreigabe. Ein Menü mit allen
Einstellungen, unten zwei Knöpfe:

- **Hier slicen:** das Handy slict selbst mit dem **Mini-Slicer** (OrcaSlicer 2.5.3 als
  WebAssembly, Ordner [`slicer/`](slicer/README.md)), auch offline. Drucker: Prusa CORE One
  und CORE One L HF, jeweils 0,4-mm-Düse.
- **Am Mac slicen:** der Mac slict mit **OrcaSlicer**, mit denselben Einstellungen; dazu die
  Drucker, die nur der Mac kennt (`config.toml`, z. B. U1, MINI).

Beide Wege enden in derselben Ergebniskarte: Vorschau, G-Code herunterladen, an den Drucker
senden (über den Mac).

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
- **Mini-Slicer**: Quellcode und Build in `slicer/`; `slicer/web/install-app.sh` legt das fertige
  Modul nach `vendor/slicer/` (rund 14 MB) und erzeugt `sw-slicer.js` (Service-Worker-Teil:
  COOP/COEP-Kopfzeilen für die Threads, eigener Offline-Speicher für den Slicer).
- **App-Test** nach jedem Veröffentlichen, vor dem Commit: `bash slicer/web/app-test.sh` (auf dem Mac,
  Chrome ohne Fenster, Mac-Dienst mit Testkonfiguration und PrusaLink-Ersatz; alle Zeilen `OK`).
