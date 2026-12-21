# Print Bridge

The **STL Viewer** plus a **Slice** button – built for one person and their own printers:
open a model on the phone, inspect it, check it, orient it – then slice it and send the
G-code straight to the printer. No cloud, no port forwarding. One sheet holds all
settings, with two buttons at the bottom:

- **Slice here:** the phone slices by itself with the **Mini-Slicer** (OrcaSlicer 2.5.3 as
  WebAssembly, folder [`slicer/`](slicer/README.md)), also offline. Printers: Prusa CORE One,
  CORE One L HF, MINI, MINI IS, MK3S/MK3S+, MK3.5, MK4 and MK4S, each with a 0.4 mm nozzle.
- **Slice on the Mac:** the Mac slices with **OrcaSlicer** and the same settings; this also
  covers printers that only the Mac knows (`config.toml`, e.g. the Snapmaker U1).

Both ways end in the same result card: preview, download the G-code, send it to the printer
(through the Mac).

```
Phone (Print Bridge)  ──HTTPS, home network/WireGuard──▶  Mac (service + OrcaSlicer CLI)
                                                           ├─ PrusaLink ─▶ CORE One, MINI
                                                           └─ Moonraker ─▶ Snapmaker U1, Voron 0
```

## Contents

- **App** (`index.html`, `app.js`, `sw.js`, `manifest.webmanifest`, `vendor/`): built from the
  source in the [stl-viewer](https://github.com/Koffeekooker/stl-viewer) repository
  (`./publish-print-bridge.sh ../print-bridge`). **Do not edit it by hand here** – changes
  belong in stl-viewer so that both apps stay identical.
- **Own parts**: `icons/` (a different app icon) and `server/` – the service for the Mac.
  Setup: [`server/README.md`](server/README.md).
- **Mini-Slicer**: source and build in `slicer/`; `slicer/web/install-app.sh` puts the finished
  module into `vendor/slicer/` (about 14 MB) and generates `sw-slicer.js` (the service-worker part:
  COOP/COEP headers for the threads, a separate offline cache for the slicer).
- **App test** after every publish, before the commit: `bash slicer/web/app-test.sh` (on the Mac,
  headless Chrome, Mac service with a test configuration and a PrusaLink stand-in; every line must say `OK`).
- **Self test** for devices: `selbsttest/` (opens in the browser of the device to be checked).
