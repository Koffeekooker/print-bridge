# Print Bridge

The **STL Viewer** plus a **Slice** button – built for one person and their own printers:
open a model on the phone, inspect it, check it, orient it – then slice it and send the
G-code straight to the printer. No cloud, no port forwarding. One sheet holds all
settings, with two buttons at the bottom:

- **Slice here:** the phone slices by itself with the **Mini-Slicer** (OrcaSlicer 2.5.3 as
  WebAssembly, folder [`slicer/`](slicer/README.md)), also offline. Printers: Prusa CORE One,
  CORE One L HF, MINI IS, MK3.5, MK3.9S, MK4 and Voron 0, each with a 0.4 mm nozzle.
- **Slice on the server:** the **Orca server** (a small service on your own Mac, folder
  [`server/`](server/README.md), [Anleitung auf Deutsch](server/README.de.md)) slices with **OrcaSlicer** and the same settings; this also
  covers printers with several heads (Snapmaker U1, CORE One INDX 4T and 8T): a multi-colour 3MF, each colour on the
  head you tap, optional prime tower, supports on a head of their own.

Both ways end in the same result: preview, save the G-code, print. Printers are set up in the app's
settings (PrusaLink or Klipper/Moonraker). Status and printing go through the Orca server, because a
browser page may not talk to PrusaLink itself (it sends no CORS headers). The app shows whether a printer
is ready, printing (% and time left), finished or has an error, and asks before it starts a print.

```
Phone (Print Bridge)  ──HTTPS, home network/WireGuard──▶  Orca server (Mac: service + OrcaSlicer CLI)
                                                           ├─ PrusaLink ─▶ CORE One, MINI IS …
                                                           └─ Moonraker ─▶ Snapmaker U1, Voron 0
```

## Contents

- **App** (`index.html`, `app.js`, `sw.js`, `manifest.webmanifest`, `vendor/`): built from the
  source in the [stl-viewer](https://github.com/Koffeekooker/stl-viewer) repository
  (`./publish-print-bridge.sh ../print-bridge`). **Do not edit it by hand here** – changes
  belong in stl-viewer so that both apps stay identical.
- **Own parts**: `icons/` (a different app icon) and `server/` – the Orca server (macOS only so far).
  Setup: [`server/README.md`](server/README.md).
- **Mini-Slicer**: source and build in `slicer/`; `slicer/web/install-app.sh` puts the finished
  module into `vendor/slicer/` (about 14 MB) and generates `sw-slicer.js` (the service-worker part:
  COOP/COEP headers for the threads, a separate offline cache for the slicer).
- **App test** after every publish, before the commit: `bash slicer/web/app-test.sh` (on the Mac,
  headless Chrome, Mac service with a test configuration and a PrusaLink stand-in; every line must say `OK`).
- **Self test** for devices: `selbsttest/` (opens in the browser of the device to be checked).

## License

**GNU Affero General Public License 3.0**, see [`LICENSE`](LICENSE).

- The Mini-Slicer is based on [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer) 2.5.3 (AGPL-3.0).
  What was changed: [`slicer/README.md`](slicer/README.md#license-and-origin).
- `vendor/occt/`: OpenCascade / occt-import-js, LGPL-2.1 (license texts in that folder).
- Libraries below `slicer/orca/deps_src/` and `slicer/mathlib/` keep their own licenses.

This is an independent project, not made or endorsed by the OrcaSlicer developers.
