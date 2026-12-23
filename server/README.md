# Orca server – a self-built “EasyPrint” on the Mac

The app calls this service **Orca server**. So far it runs on macOS only.

The phone (the **Print Bridge** app) sends the model to the Mac. There OrcaSlicer slices it
on the command line, and with one tap the G-code goes straight to the printer
(PrusaLink or Moonraker). Everything stays in the home network; **no port** is opened on
the router. When away from home, switch WireGuard on first.

## Setup on the Mac (once)

```bash
cd ~
git clone https://github.com/Koffeekooker/print-bridge.git
cd print-bridge/server
./install.sh
```

Then open `config.toml` and enter the printers' addresses and PrusaLink credentials.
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

The certificate is valid for your Mac only. Anyone who does not have it sees a warning –
nothing more.

## In the app

Open a model → **🖨️ Slice** → ⚙ Connection → enter the address `https://<IP of the Mac>:8443` and the
token (shown by `install.sh` at the end). The first time, Chrome asks whether the site may access
devices on the local network → **Allow**.

**Slice on the server:** `POST /api/slice` receives, besides printer, process and filament profile, the
phone's settings as `sets` (JSON list of `key=value`, the same as for the Mini-Slicer,
e.g. `top_shell_layers=2`). With changes, the service writes a complete process or filament profile
(parents and `include` templates resolved), because Orca 2.5.3 finds parent profiles only in its own
`system` folder (otherwise error 251). Only known keys are accepted. Orca without a window writes no
thumbnails for the printer display; the app renders them (sizes from `/api/info`, `thumbnails` per printer)
and sends them along as `thumbs`; `thumbnails.py` encodes them like Orca (QOI/PNG) and inserts them behind
the G-code header.

**Slice here** (Mini-Slicer on the phone): to send, the app posts the finished G-code to
`POST /api/gcode`; the service checks that it was sliced for this printer's profile
(`printer_settings_id` in the G-code), stores it as a job and uploads it as usual.

**PrusaLink login:** `password` (user is always `maker`, HTTP Digest) as shown on the printer under
Settings → Network → PrusaLink; `api_key` only for older firmware without a password.

**Orca 2.5.3:** the bundled system profiles are now packed (`.opc`). Then enter, in `config.toml`
under `[server]`, the JSON profiles of the same Orca tag, e.g.
`profile_dirs = ["~/Projekte/orca-2.5.3/resources/profiles"]` (it must contain the vendor folders of all
configured printers and `OrcaFilamentLibrary`).

## Useful

| Task | Command |
|---|---|
| Log | `tail -50 /tmp/print-bridge.log` |
| Restart | `launchctl kickstart -k gui/$(id -u)/local.print-bridge` |
| Update | `cd ~/print-bridge && git pull && cd server && ./install.sh` |
| Stop | `launchctl bootout gui/$(id -u)/local.print-bridge` |
| Last Orca call | `~/Library/Caches/print-bridge/<job>/command.txt` and `orca.log` |

Saved new profiles in Orca? Restart the service and they are there.
Slice results are deleted automatically after 24 hours.
