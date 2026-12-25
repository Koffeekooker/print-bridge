# Orca server – a self-built “EasyPrint” on the Mac

The app calls this service **Orca server**. So far it runs on macOS only.

[Deutsche Anleitung](README.de.md)

The phone (the **Print Bridge** app) sends the model to the Mac. There OrcaSlicer slices it
on the command line, and with one tap the G-code goes straight to the printer
(PrusaLink or Moonraker). Everything stays in the home network; **no port** is opened on
the router. When away from home, switch WireGuard on first.

## Setup on the Mac (once)

You need OrcaSlicer **2.5.3** in the Applications folder (opened once by hand) and
[Homebrew](https://brew.sh).

```bash
brew install git uv
cd ~
git clone https://github.com/Koffeekooker/print-bridge.git
# printer profiles: Orca 2.5.3 ships its own only packed (.opc), the server needs them as JSON (about 120 MB)
git clone --depth 1 --branch v2.5.3 --filter=blob:none --sparse https://github.com/SoftFever/OrcaSlicer.git orca-2.5.3
(cd orca-2.5.3 && git sparse-checkout set resources/profiles)
cd ~/print-bridge/server
./install.sh
```

Then edit `config.toml` (`open -e config.toml`):

1. In `[server]`, remove the `#` before
   `profile_dirs = ["~/orca-2.5.3/resources/profiles"]`. Without it no printer is found.
2. Printers are easiest to set up **in the app** (see below). A `[[printer]]` block is only needed for a printer the
   phone cannot slice for (the ones with several heads, U1 and CORE One INDX, are offered without a block) or for a list of your own profiles. Delete the examples you do not need.
   `machine` must be spelled exactly as in Orca:

| Printer | `machine` |
|---|---|
| Prusa CORE One / One+ | `Prusa CORE One 0.4 nozzle` |
| Prusa CORE One L (HF) | `Prusa CORE One L HF 0.4 nozzle` |
| Prusa MINI IS (input shaper) | `Prusa MINIIS 0.4 nozzle` |
| Prusa MK3.5 | `Prusa MK3.5 0.4 nozzle` |
| Prusa MK3.9S | `Prusa MK3.9S 0.4 nozzle` |
| Prusa MK4 | `Prusa MK4 0.4 nozzle` |
| Voron 0 | `Voron 0.1 0.4 nozzle` |
| Snapmaker U1 | `Snapmaker U1 (0.4 nozzle)` |
| Prusa CORE One INDX, 4 or 8 tools | `Prusa CORE One INDX 4T HF 0.4 nozzle`, `Prusa CORE One INDX 8T HF 0.4 nozzle` |

Restart the service and test everything:

```bash
launchctl kickstart -k gui/$(id -u)/local.print-bridge
.venv/bin/python slicer_server.py --test
```

The test slices a 20 mm cube on every printer (nothing is uploaded).

## Certificate on the phone (once)

`install.sh` puts **Print-Bridge-Zertifikat.crt** on the desktop.

1. Get the file onto the phone (e.g. by mailing it to yourself or via a cloud drive).
2. Samsung: Settings → Security and privacy → More security settings →
   Install from device storage → **CA certificate** → choose the file.
3. Close Chrome completely and open it again.

To check, open the address in Chrome: a short text with `"ok":true` and no warning means it works.
Only pass on this file; the private key `rootCA-key.pem` stays on the Mac.

Give the Mac and the printers fixed addresses in the router. If the Mac's address changes, run
`./install.sh` again (the certificate on the phone stays valid) and enter the new address in the app.

## In the app

1. **⚙ Settings** → **Orca server** → enter the address `https://<IP of the Mac>:8443` and the
   token (shown by `install.sh` at the end) → **Connect**. The first time, Chrome asks whether the site may access
   devices on the local network → **Allow**.
2. **⚙ Settings** → **Printers** → **+ Add**: model, IP address and, for PrusaLink, the password (user `maker`;
   on the printer: Settings → Network → PrusaLink). Klipper needs the IP address only. **Test**, then **Save**.

The printer data stays on the phone and goes only to your own server, with each request; the server does not
store it. Klipper printers need the macros `PRINT_START` and `PRINT_END` in their `printer.cfg`; without
`PRINT_START` the server does not start a print.

## Technical details

**Printers:** `POST /api/status` returns the state of several printers, each given by its `id` from `config.toml` or by
its connection data from the app; `POST /api/jobs/{job}/send` takes `connection` the same way. Only addresses in the
home network are accepted. The server refuses to start a print while the printer is busy, and G-code that was
sliced for another printer. See `printers.py`; test with stand-in printers: `python test_printers.py`.

**Slice on the server:** `POST /api/slice` receives, besides printer, process and filament profile, the
phone's settings as `sets` (JSON list of `key=value`, the same as for the Mini-Slicer,
e.g. `top_shell_layers=2`). With changes, the service writes a complete process or filament profile
(parents and `include` templates resolved), because Orca 2.5.3 finds parent profiles only in its own
`system` folder (otherwise error 251). Only known keys are accepted. Orca without a window writes no
thumbnails for the printer display; the app renders them (sizes from `/api/info`, `thumbnails` per printer)
and sends them along as `thumbs`; `thumbnails.py` encodes them like Orca (QOI/PNG) and inserts them behind
the G-code header.

**Several heads** (`multicolor.py`; the same steps for slicing on the phone are in `src/prepare-3mf.js` of the STL Viewer repository): for the Snapmaker U1 and the CORE One INDX the app sends the original 3MF and, in `multi`,
the filament profile and colour of each head, the head for each colour of the file, the rotation, the prime tower on/off and the head
for supports (`parse_multi`). Since 1.6 also the purge volume per change of the head (`prime_volume`), whether the support head prints
the whole supports or only the interface (`support_part`) and whether supports of another material touch the model
(`support_gap0`, with the values OrcaSlicer recommends for it; since 1.7 also for whole supports). `support_head` 0 with supports on
lets Orca take the head that prints the layer anyway; `multi_sets` and `multiSettings()` in `slicer/web/slicer-settings.js`
turn them into the same Orca settings. The server changes a copy of the 3MF: head numbers (also of painted triangles), rotation, and it
removes settings the app sends itself, because settings stored at an object win over the profile. Several copies keep their
layout if it fits. The U1 reports what is loaded (`print_task_config`, in `/api/status` as `heads`); before a print starts the
server compares that with the G-code and refuses empty heads or another material. Test with the real Orca: `python test_multicolor.py`.

**Copies** (since 1.8): the field `copies` (1 to 99, missing = 1). Over 1, `model` is a 3MF: the one with colours, whose objects are
copied by `multicolor.py`, else one with the copies already in it, built by the app (`copies3mf` in `src/prepare-3mf.js`; the phone slices
the same file). Orca arranges the copies; `features` contains `copies`.

**Slice here** (Mini-Slicer on the phone): to send, the app posts the finished G-code to
`POST /api/gcode`; the service checks that it was sliced for this printer's profile
(`printer_settings_id` in the G-code), stores it as a job and uploads it as usual.

**PrusaLink login:** `password` (user is always `maker`, HTTP Digest) as shown on the printer under
Settings → Network → PrusaLink; `api_key` only for older firmware without a password.

**Profiles:** `profile_dirs` must contain the vendor folders of all configured printers and
`OrcaFilamentLibrary`, from the same Orca version as the installed app.

## Useful

| Task | Command |
|---|---|
| Log | `tail -50 /tmp/print-bridge.log` |
| Restart | `launchctl kickstart -k gui/$(id -u)/local.print-bridge` |
| Update | `cd ~/print-bridge && git pull && cd server && ./install.sh` |
| Stop until the next login | `launchctl bootout gui/$(id -u)/local.print-bridge` |
| Last Orca call | `~/Library/Caches/print-bridge/<job>/command.txt` and `orca.log` |

Saved new profiles in Orca? Restart the service and they are there.
Slice results are deleted automatically after 24 hours.
