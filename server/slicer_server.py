"""
Print Bridge – a small "EasyPrint" for the home network.

Runs on the Mac. The phone (Print Bridge app) sends a model, the Mac slices
it with the OrcaSlicer command line and – on request – uploads the G-code
to a printer (PrusaLink for Prusa printers, Moonraker for Klipper printers).

Safety:
  * only answers requests from private networks (home LAN, WireGuard VPN)
  * every API call needs the secret token from config.toml
  * nothing is opened to the internet – no port forwarding needed

Start:   .venv/bin/python slicer_server.py            (normally via launchd)
Test:    .venv/bin/python slicer_server.py --test     (slices a cube on every printer)
"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import json
import math
import os
import re
import shutil
import struct
import sys
import time
import tomllib
import uuid
import zipfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from orca_profiles import ProfileIndex
import multicolor
import printers
import thumbnails

HERE = Path(__file__).resolve().parent
VERSION = "1.8"

# ======================================================================
#  Configuration
# ======================================================================
def load_config(path: Path) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    s = cfg.setdefault("server", {})
    s.setdefault("port", 8443)
    s.setdefault("orca_app", "/Applications/OrcaSlicer.app")
    s.setdefault("orca_data", "~/Library/Application Support/OrcaSlicer")
    s.setdefault("jobs_dir", "~/Library/Caches/print-bridge")
    s.setdefault("allowed_origins", ["https://koffeekooker.github.io"])
    s.setdefault("keep_hours", 24)
    s.setdefault("slice_timeout", 900)
    if not s.get("token") or s["token"] == "CHANGE-ME":
        sys.exit("config.toml: please set [server] token (install.sh does this for you)")
    cfg.setdefault("printer", [])
    return cfg


CFG: dict = {}
PROFILES: ProfileIndex | None = None
PRINTER_INFO: list[dict] = []      # what /api/info returns, built once at start
MULTI_INFO: list[dict] = []        # the same for the printers with several heads, configured or not
SLICE_LOCK = asyncio.Lock()        # Orca uses all cores – one job at a time


def orca_binary() -> str:
    """Path of the Orca executable (macOS app bundle or a plain binary)."""
    app = Path(os.path.expanduser(CFG["server"]["orca_app"]))
    if app.suffix == ".app":
        return str(app / "Contents" / "MacOS" / "OrcaSlicer")
    return str(app)


def build_profile_index() -> ProfileIndex:
    s = CFG["server"]
    app = Path(os.path.expanduser(s["orca_app"]))
    data = Path(os.path.expanduser(s["orca_data"]))
    system_dirs = [Path(os.path.expanduser(p)) for p in s.get("profile_dirs", [])] or [
        data / "system",                          # profile updates downloaded by Orca (newer)
        app / "Contents" / "Resources" / "profiles",   # profiles shipped with the app
    ]
    user_dirs = [Path(os.path.expanduser(p)) for p in s.get("user_profile_dirs", [])] or [data / "user"]
    # printers Orca does not have (MK3.9S), derived from its profiles
    system_dirs.append(HERE.parent / "slicer" / "profiles" / "extra")
    return ProfileIndex(system_dirs, user_dirs)


# Printers with several heads; the app offers them even if config.toml does not name them
MULTI_HEAD = [("Snapmaker U1 (0.4 nozzle)", "Snapmaker U1"),
              ("Prusa CORE One INDX 4T HF 0.4 nozzle", "CORE One INDX 4T"),
              ("Prusa CORE One INDX 8T HF 0.4 nozzle", "CORE One INDX 8T")]


def build_multi_info() -> list[dict]:
    return [e for e in printer_info([{"id": "", "name": n, "machine": m} for m, n in MULTI_HEAD]) if not e["error"]]


def head_count(machine: dict) -> int:
    d = machine.get("nozzle_diameter")
    return len(d) if isinstance(d, list) else 1


def bed_range(machine: dict) -> tuple | None:
    """(x0, y0, x1, y1) of the printable area"""
    try:
        pts = [tuple(float(x) for x in v.split("x")) for v in machine.get("printable_area") or []]
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    except (ValueError, IndexError):
        return None


def first_value(v) -> str:
    return str((v[0] if v else "") if isinstance(v, list) else v or "")


def build_printer_info() -> list[dict]:
    return printer_info(CFG["printer"])


def printer_info(wanted: list[dict]) -> list[dict]:
    """For every printer in config.toml: matching process/filament presets
    and sensible defaults. Errors are reported instead of crashing."""
    out = []
    for p in wanted:
        entry = {"id": p["id"], "name": p.get("name", p["id"]), "machine": p["machine"],
                 "upload": p.get("upload", "none"), "error": None,
                 "processes": [], "filaments": [], "default_process": None, "default_filament": None}
        preset = PROFILES.find(p["machine"])
        if preset is None or preset.type != "machine":
            entry["error"] = f"Druckerprofil „{p['machine']}“ nicht gefunden"
            out.append(entry)
            continue
        merged = PROFILES.merged(preset)
        procs = PROFILES.compatible(preset, "process")
        fils = PROFILES.compatible(preset, "filament")
        if p.get("processes"):
            procs = [x for x in p["processes"] if x in procs] or procs
        if p.get("filaments"):
            fils = [x for x in p["filaments"] if x in fils] or fils
        elif p.get("filament_filter"):
            keep = [x for x in fils if any(k.lower() in x.lower() for k in p["filament_filter"])]
            fils = keep or fils
        entry["processes"], entry["filaments"] = procs, fils

        def pick(wanted, options, fallback_words):
            for w in ([wanted] if isinstance(wanted, str) else wanted or []):
                if w in options:
                    return w
            for word in fallback_words:
                for o in options:
                    if word.lower() in o.lower():
                        return o
            return options[0] if options else None

        entry["default_process"] = pick(p.get("default_process") or merged.get("default_print_profile"),
                                        procs, ["0.20", "standard"])
        entry["default_filament"] = pick(p.get("default_filament") or merged.get("default_filament_profile"),
                                         fils, ["Generic PETG", "PETG"])
        # display thumbnails the profile asks for; the phone renders them for "Am Mac slicen"
        entry["thumbnails"] = [list(t) for t in thumbnails.profile_sizes(merged)]
        bed = merged.get("printable_area") or []
        try:   # "0x0","250x0","250x220","0x220" -> 250 x 220
            xs = [float(v.split("x")[0]) for v in bed]
            ys = [float(v.split("x")[1]) for v in bed]
            entry["bed"] = [max(xs) - min(xs), max(ys) - min(ys), float(merged.get("printable_height", 0))]
        except (ValueError, IndexError):
            entry["bed"] = None
        vendor = PROFILES.vendor_of(preset)

        def shells(name):       # layers top / bottom and their minimum thickness, shown in the app's menu
            d = PROFILES.merged(PROFILES.find(name, vendor))
            try:
                return [int(first_value(d[k + "_shell_layers"])) for k in ("top", "bottom")] + \
                       [float(first_value(d.get(k + "_shell_thickness")) or 0) for k in ("top", "bottom")]
            except (KeyError, ValueError):
                return None
        entry["shells"] = {n: v for n in procs if (v := shells(n))}
        entry["heads"] = head_count(merged)
        entry["bed_type"] = p.get("bed_type") or merged.get("default_bed_type") or "High Temp Plate"
        if entry["heads"] > 1:
            entry["filament_types"] = {f: first_value(PROFILES.merged(PROFILES.find(f, vendor)).get("filament_type")) for f in fils}
            proc = PROFILES.find(entry["default_process"] or "", vendor)
            entry["tower"] = bool(proc) and first_value(PROFILES.merged(proc).get("enable_prime_tower")) == "1"
            # mm³ per change of the head (Orca's default is 45), and filaments made for supports
            entry["prime_volume"] = {n: float(first_value(PROFILES.merged(PROFILES.find(n, vendor)).get("prime_volume")) or 45) for n in procs}
            entry["support_filaments"] = [f for f in fils if is_support(PROFILES.find(f, vendor))]
        out.append(entry)
    return out


def is_support(preset) -> bool:
    """a filament made for supports, as Orca marks it"""
    d = PROFILES.merged(preset)
    return "1" in (first_value(d.get("filament_is_support")), first_value(d.get("filament_soluble")))


def other_material(preset, others) -> bool:
    """Does it not weld to the other filaments? Only then supports may touch the model
    (the same rule as otherMaterial() in slicer-settings.js)."""
    weld = {"PETG": "PET", "PCTG": "PET", "ASA": "ABS"}

    def family(p):
        kind = re.split(r"[-+ \d]", first_value(PROFILES.merged(p).get("filament_type")) or "")[0].upper()
        return weld.get(kind, kind)
    own = family(preset)
    return bool(own) and all(p.name != preset.name and family(p) and (is_support(preset) or family(p) != own) for p in others)


def filament_for(info: dict, head: dict) -> str | None:
    """Filament profile for what a head reports, e.g. PLA / Generic / "" -> "Generic PLA @U1 0.4 nozzle".
    The type always matches; brand and kind (Silk, Matte) as far as Orca has such a profile."""
    kind, vendor, sub = head.get("type") or "", head.get("vendor") or "", head.get("sub") or ""
    fits = [f for f, k in info["filament_types"].items() if k.upper() == kind.upper()]
    short = {re.split(r"\s*@", f)[0].lower(): f for f in reversed(fits)}
    for name in (f"{vendor} {kind} {sub}", f"{vendor} {sub} {kind}", f"Generic {kind} {sub}", f"{vendor} {kind}", f"Generic {kind}"):
        if (hit := short.get(" ".join(name.split()).lower())):
            return hit
    return fits[0] if fits else None


def printer_cfg(pid: str) -> dict:
    for p in CFG["printer"]:
        if p["id"] == pid:
            return p
    raise HTTPException(404, f"Unbekannter Drucker {pid}")


def printer_host(p: dict) -> str:
    """Host from config.toml, or from Orca's own printer preset (print_host),
    e.g. the U1 preset where the Klipper address is already stored."""
    host = p.get("host")
    if not host:
        preset = PROFILES.find(p["machine"])
        host = PROFILES.merged(preset).get("print_host", "") if preset else ""
    if not host:
        # your own Orca printer preset based on this one, e.g. the U1 copy
        # in which you entered the Klipper address
        for u in PROFILES.user.values():
            if u.type == "machine" and u.data.get("inherits") == p["machine"] and u.data.get("print_host"):
                host = u.data["print_host"]
                break
    if not host:
        raise HTTPException(400, f"Für {p.get('name', p['id'])} ist keine Adresse eingetragen")
    return host


def cfg_connection(p: dict) -> dict:
    """Connection (see printers.py) of a printer in config.toml"""
    return {"type": p.get("upload", "none"), "host": printer_host(p), "user": p.get("username", "maker"),
            "password": p.get("password"), "api_key": p.get("api_key")}


def app_connection(c: dict) -> dict:
    """Connection sent by the app; only used for this request, never stored or logged"""
    if not isinstance(c, dict) or c.get("type") not in ("prusalink", "moonraker"):
        raise HTTPException(400, "Unbekannter Anschluss")
    return {k: str(c.get(k) or "")[:200] for k in ("type", "host", "user", "password")}


# ======================================================================
#  Web app, CORS and access control
# ======================================================================
app = FastAPI(title="Print Bridge", docs_url=None, redoc_url=None)


def client_is_private(request: Request) -> bool:
    try:
        ip = ipaddress.ip_address(request.client.host)
    except (ValueError, AttributeError):
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


async def guard(request: Request, call_next):
    """Registered in main() AFTER the CORS middleware, so it wraps it and can
    also add its header to CORS preflight answers."""
    # 1) only home network / VPN clients
    if not client_is_private(request):
        return JSONResponse({"detail": "Nur aus dem Heimnetz erreichbar"}, status_code=403)
    # 2) token for every API call (preflight OPTIONS requests carry no headers)
    if request.url.path.startswith("/api/") and request.method != "OPTIONS":
        token = request.headers.get("x-token") or request.query_params.get("token")
        if token != CFG["server"]["token"]:
            return JSONResponse({"detail": "Falscher Schlüssel"}, status_code=401)
    response = await call_next(request)
    # Chrome asks public pages (GitHub Pages) for permission to talk to
    # devices in the local network; this header says "yes, allowed".
    response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


# ======================================================================
#  API
# ======================================================================
@app.get("/")
async def root():
    return {"app": "Print Bridge", "version": VERSION, "ok": True}


@app.get("/api/info")
async def info():
    # features: what an app may use (older servers lack the key)
    return {"version": VERSION, "features": ["status", "connection", "machine", "multi", "support_part", "support_gap0", "copies"],
            "printers": PRINTER_INFO, "multi": MULTI_INFO}


@app.post("/api/status")
async def printer_states(request: Request):
    """{"printers": [{"ref", "id"} (config.toml) or {"ref", type, host, user, password} (app)]}
    -> {ref: status}, see printers.py"""
    body = await request.json()
    items = body.get("printers") if isinstance(body, dict) else None
    if not isinstance(items, list) or len(items) > 20 or not all(isinstance(x, dict) for x in items):
        raise HTTPException(400, "printers: Liste erwartet")

    async def one(x: dict) -> dict:
        try:
            machine = printer_cfg(x["id"])["machine"] if x.get("id") else x.get("machine")
            s = await printers.status(cfg_connection(printer_cfg(x["id"])) if x.get("id") else app_connection(x))
        except HTTPException as e:
            return {"state": "offline", "message": e.detail}
        info = next((i for i in PRINTER_INFO + MULTI_INFO if i["machine"] == machine and "filament_types" in i), None)
        for h in s.get("heads") or [] if info else []:
            if h["loaded"]:
                h["filament"] = filament_for(info, h)
        return s
    done = await asyncio.gather(*(one(x) for x in items))
    return {str(x.get("ref") or x.get("id")): d for x, d in zip(items, done)}


@app.post("/api/reload")
async def reload_profiles():
    """Re-read Orca's presets, e.g. after you saved a new profile in Orca."""
    global PROFILES, PRINTER_INFO, MULTI_INFO
    PROFILES = build_profile_index()
    PRINTER_INFO, MULTI_INFO = build_printer_info(), build_multi_info()
    return {"ok": True, "printers": len(PRINTER_INFO)}


def jobs_dir() -> Path:
    d = Path(os.path.expanduser(CFG["server"]["jobs_dir"]))
    d.mkdir(parents=True, exist_ok=True)
    return d


def cleanup_jobs():
    limit = time.time() - CFG["server"]["keep_hours"] * 3600
    for d in jobs_dir().iterdir():
        if d.is_dir() and d.stat().st_mtime < limit:
            shutil.rmtree(d, ignore_errors=True)


def safe_name(name: str, maxlen: int = 40) -> str:
    """Printer-friendly file name: ASCII letters, digits, - and _ only."""
    repl = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
    name = "".join(repl.get(c, c) for c in name)
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    return (name or "modell")[:maxlen]


# Orca settings the app may send in "sets" (the phone settings, slicer-settings.js orcaSettings).
# Filament keys go into the filament preset, curr_bed_type is decided here (bed_type below).
PROCESS_SET_KEYS = {
    "wall_loops", "brim_type", "brim_width", "brim_object_gap", "sparse_infill_density",
    "sparse_infill_pattern", "enable_support", "support_type", "support_style",
    "support_threshold_angle", "support_on_build_plate_only", "top_shell_layers",
    "top_shell_thickness", "bottom_shell_layers", "bottom_shell_thickness",
}
FILAMENT_SET_KEYS = {
    "hot_plate_temp", "hot_plate_temp_initial_layer", "textured_plate_temp",
    "textured_plate_temp_initial_layer", "cool_plate_temp", "cool_plate_temp_initial_layer",
    "nozzle_temperature", "nozzle_temperature_initial_layer",
}


def parse_sets(sets: str) -> tuple[dict, dict]:
    """'["wall_loops=3", ...]' -> (process changes, filament changes); unknown keys are refused."""
    if not sets.strip():
        return {}, {}
    try:
        items = json.loads(sets)
        assert isinstance(items, list)
    except (ValueError, AssertionError):
        raise HTTPException(400, "sets: JSON-Liste erwartet")
    proc, fil = {}, {}
    for kv in items:
        k, sep, v = str(kv).partition("=")
        k = k.strip()
        if not sep:
            raise HTTPException(400, f"sets: „{kv}“ ist kein key=value")
        if k in PROCESS_SET_KEYS:
            proc[k] = v.strip()
        elif k in FILAMENT_SET_KEYS:
            fil[k] = [v.strip()]          # filament values are lists (one per extruder)
        elif k != "curr_bed_type":
            raise HTTPException(400, f"sets: „{k}“ wird nicht angenommen")
    return proc, fil


def preset_with_changes(preset, changes: dict, kind: str, workdir: Path) -> str:
    """Returns the file for Orca: the system preset itself, or with changes a
    self-contained user preset. Orca 2.5.3 finds the parent of a user preset only in its
    data folder "system", which does not exist here (it ships its profiles packed, .opc)
    -> error 251. So the inherits chain is resolved from profile_dirs (like flatten.py)."""
    if not changes:
        return str(preset.path)
    data = dict(PROFILES.merged(preset))
    for k in ("inherits", "setting_id", "include"):
        data.pop(k, None)
    data.update({"type": kind, "name": f"{preset.name} (Handy)", "from": "user",
                 "instantiation": "true", **changes})
    f = workdir / f"{kind}.json"
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return str(f)


def machine_file(preset, workdir: Path) -> str:
    """Printer profile for Orca. Our own ones (profiles/extra) are resolved into one file, because
    Orca does not find their parent (see preset_with_changes)."""
    if "extra" not in preset.path.parts:
        return str(preset.path)
    data = dict(PROFILES.merged(preset))
    for k in ("inherits", "setting_id", "include"):
        data.pop(k, None)
    f = workdir / "machine.json"
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return str(f)


def process_with_overrides(process: str, opts: dict, workdir: Path, extra: dict | None = None) -> str:
    """Returns the file for --load-settings. Without changes: the system
    preset file itself. With changes: a self-contained user preset (parent settings merged in)."""
    preset = PROFILES.find(process)
    if preset is None:
        raise HTTPException(400, f"Prozessprofil „{process}“ nicht gefunden")
    changes: dict[str, str] = {}
    sup = opts.get("supports", "profile")
    if sup == "off":
        changes["enable_support"] = "0"
    elif sup in ("normal", "tree"):
        changes["enable_support"] = "1"
        changes["support_type"] = "normal(auto)" if sup == "normal" else "tree(auto)"
    brim = opts.get("brim", "profile")
    if brim == "off":
        changes["brim_type"] = "no_brim"
    elif brim == "auto":
        changes["brim_type"] = "auto_brim"
    elif brim == "outer":
        changes["brim_type"] = "outer_only"
    infill = str(opts.get("infill", "")).strip()
    if infill.isdigit():
        changes["sparse_infill_density"] = f"{int(infill)}%"
    walls = str(opts.get("walls", "")).strip()
    if walls.isdigit():
        changes["wall_loops"] = walls
    changes.update(extra or {})
    return preset_with_changes(preset, changes, "process", workdir)


PRIME_RANGE = (1, 200)             # mm³, what is accepted for "prime_volume"


def parse_multi(text: str, machine: dict, vendor: str) -> dict | None:
    """The app's choice for a printer with several heads:
    {"heads": [{"filament", "color"} or null, ...], "map": {"1": 2, ...} (3MF: colour -> head) or "head": 2
     (one colour), "tower": bool, "support_head": 3 or 0 (no supports, or Orca takes the head that prints the layer anyway), "rotation": [x, y, z, w] or null}
    Since 1.6, each may be missing (then as in 1.5): "prime_volume": mm³ per change of the head, null = profile;
    "support_part": "all" or "interface" (the rest of the supports is printed by a head of the model);
    "support_gap0": true = supports touch the model, only if the support head has another material (until 1.6 only for "interface")"""
    if not text.strip():
        return None
    n = head_count(machine)

    def bad(what):
        return HTTPException(400, f"multi: {what}")
    try:
        m = json.loads(text)
        heads = m["heads"]
        assert isinstance(heads, list) and n > 1 and len(heads) == n
        files = [PROFILES.find(h["filament"], vendor) if h else None for h in heads]
        mapping = {int(k): int(v) for k, v in (m.get("map") or {}).items()}
        head, support = int(m.get("head") or 0), int(m.get("support_head") or 0)
        rot = [float(x) for x in m["rotation"]] if m.get("rotation") else None
        assert rot is None or len(rot) == 4
        volume = None if m.get("prime_volume") is None else float(m["prime_volume"])
        assert volume is None or math.isfinite(volume)
        part, gap0 = m.get("support_part"), m.get("support_gap0", False)
        assert part in (None, "all", "interface") and isinstance(gap0, bool)
    except (ValueError, KeyError, TypeError, AttributeError, AssertionError):
        raise bad("ungültige Angaben")
    for i, (h, f) in enumerate(zip(heads, files)):
        if h and (f is None or f.type != "filament"):
            raise bad(f"Filamentprofil „{h['filament']}“ (Kopf {i + 1}) nicht gefunden")
    if not mapping and not head:
        raise bad("kein Kopf gewählt")
    for v in [*mapping.values(), *([head] if head else []), *([support] if support else [])]:
        if not 1 <= v <= n or not files[v - 1]:
            raise bad(f"Kopf {v} ist leer")
    if gap0 and not (support and part and other_material(files[support - 1], [files[v - 1] for v in {*mapping.values(), head} if v])):
        raise bad("Abstand 0 mm geht nur, wenn der Stützkopf anderes Material hat als das Modell")
    spare = next(f for f in files if f)         # empty heads need some profile, they are never used
    return {"files": [f or spare for f in files], "map": mapping, "head": head, "support": support, "rotation": rot,
            "colours": multicolor.distinct_colours([(h or {}).get("color") or "#FFFFFF" for h in heads]),
            "tower": bool(m.get("tower")), "part": part, "gap0": gap0,
            "volume": None if volume is None else min(max(volume, PRIME_RANGE[0]), PRIME_RANGE[1])}


def multi_sets(heads: dict) -> tuple[dict, set]:
    """parse_multi() -> (Orca settings, settings of these that win over those stored at an object of the 3MF).
    The same as multiSettings() in slicer-settings.js."""
    support = str(heads["support"])
    sets = {"enable_prime_tower": "1" if heads["tower"] else "0",
            "support_filament": "0" if heads["part"] == "interface" else support, "support_interface_filament": support}
    if heads["volume"] is not None:
        sets["prime_volume"] = f"{heads['volume']:g}"
    if heads["gap0"]:           # what OrcaSlicer 2.5.3 recommends for an interface of support material (Tab.cpp)
        sets.update({"support_top_z_distance": "0", "support_interface_spacing": "0", "support_interface_pattern": "rectilinear_interlaced"})
    return sets, set(sets) if heads["part"] else set()


MAX_COPIES = 99


def parse_copies(text: str) -> int:
    """the field "copies" (since 1.8); missing = 1"""
    if not text.strip():
        return 1
    if not re.fullmatch(r"\d{1,3}", text.strip()) or not 1 <= int(text) <= MAX_COPIES:
        raise HTTPException(400, f"copies: Zahl von 1 bis {MAX_COPIES} erwartet")
    return int(text)


PATH_CONFLICT = (155, -101)        # CLI_GCODE_PATH_CONFLICTS (-101, as an exit code 155): part and tower collide

PARTLY_INSIDE = (204, -52)         # CLI_OBJECTS_PARTLY_INSIDE
TOO_MANY = "Die Teile passen nicht auf eine Platte. Bitte weniger Teile auf die Platte legen."


async def run_orca(cmd: list[str], work: Path) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, cwd=str(work))
    try:
        log, _ = await asyncio.wait_for(proc.communicate(), CFG["server"]["slice_timeout"])
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(504, "Slicen hat zu lange gedauert")
    return proc.returncode, log.decode("utf-8", "replace")


@app.post("/api/slice")
async def slice_model(
    model: UploadFile = File(...),
    printer: str = Form(""),
    process: str = Form(...),
    filament: str = Form(...),
    supports: str = Form("profile"),
    brim: str = Form("profile"),
    infill: str = Form(""),
    walls: str = Form(""),
    name: str = Form("modell"),
    sets: str = Form(""),
    thumbs: UploadFile | None = File(None),
    thumb_sizes: str = Form(""),
    machine: str = Form(""),
    multi: str = Form(""),
    copies: str = Form(""),
):
    """Slice with Orca on the Mac, for a printer of config.toml ("printer") or for any printer
    profile Orca has ("machine"). The app sends the same Orca settings as for the
    Mini-Slicer in "sets" (JSON list of key=value); supports/brim/infill/walls are the
    older form fields and still work. "multi" (printers with several heads): see parse_multi.
    "copies" over 1: "model" is a 3MF - the one with colours, whose objects are copied here, else one
    made by the app with the copies already in it (the same file the phone slices)."""
    p = printer_cfg(printer) if printer else {"id": "", "machine": machine}
    count = parse_copies(copies)
    proc_sets, fil_sets = parse_sets(sets)
    try:
        pictures = thumbnails.parse_upload(await thumbs.read(), thumb_sizes) if thumbs else []
    except ValueError as e:
        raise HTTPException(400, f"Vorschaubilder: {e}")
    preset = PROFILES.find(p["machine"])
    fil = PROFILES.find(filament, PROFILES.vendor_of(preset) if preset else "")
    if preset is None or preset.type != "machine" or fil is None:
        missing = p["machine"] if preset is None or preset.type != "machine" else filament
        raise HTTPException(400, f"Profil „{missing}“ nicht gefunden (profile_dirs in config.toml)")

    merged_machine = PROFILES.merged(preset)
    heads = parse_multi(multi, merged_machine, PROFILES.vendor_of(preset))
    if heads:
        head_sets, own_keys = multi_sets(heads)
        proc_sets.update(head_sets)

    cleanup_jobs()
    job = uuid.uuid4().hex[:12]
    work = jobs_dir() / job
    out = work / "out"
    out.mkdir(parents=True)
    # Orca names the object after the file (M486 labels, "cube20.stl_id_0_copy_0"); keep the
    # phone's file name, as the Mini-Slicer does, so both ways give the same G-code
    stem = re.sub(r'[\\/:\x00-\x1f]+', '_', Path(name).stem).strip(' .') or "model"
    colours = bool(heads and heads["map"])          # a 3MF with colours, else an STL
    is_3mf = colours or count > 1
    model_path = work / f"{stem[:80]}{'.3mf' if is_3mf else '.stl'}"
    with open(model_path, "wb") as f:
        shutil.copyfileobj(model.file, f)
    arrange = True
    if colours:
        original = model_path.rename(work / "original.3mf")
        try:
            done = await asyncio.to_thread(multicolor.prepare, original, model_path, heads["map"],
                                           PROCESS_SET_KEYS | own_keys, heads["rotation"], bed_range(merged_machine), count)
        except multicolor.ModelError as e:
            raise HTTPException(400, str(e))
        original.unlink()
        arrange = not done["keep_layout"]
    elif is_3mf and not zipfile.is_zipfile(model_path):
        raise HTTPException(400, "Bei mehreren Kopien wird eine 3MF erwartet")

    process_file = process_with_overrides(
        process, {"supports": supports, "brim": brim, "infill": infill, "walls": walls}, work, proc_sets)
    filament_file = ";".join(str(f.path) for f in heads["files"]) if heads else preset_with_changes(fil, fil_sets, "filament", work)
    # Plate type: Orca picks the bed temperature by plate type. The Orca window uses the printer's
    # default_bed_type, else "High Temp Plate" (Preset::get_default_bed_type); the command line
    # would stay at "Cool Plate" and take the wrong temperature (e.g. 60 instead of 85 °C for PETG
    # on the CORE One). config.toml may set bed_type per printer.
    bed_type = p.get("bed_type") or merged_machine.get("default_bed_type") or "High Temp Plate"
    cmd = [
        orca_binary(),
        "--slice", "0",                 # all plates (we only have one)
        "--arrange", "1" if arrange else "0",     # place the model on the bed, or keep the file's layout
        "--orient", "0",                # keep the orientation chosen on the phone
        "--export-statistics",          # plate_1.statistics.json: time, weight, length
        "--outputdir", str(out),
        "--curr-bed-type", bed_type,
        "--load-settings", f"{machine_file(preset, work)};{process_file}",
        "--load-filaments", filament_file,
        *(["--filament-colour", ";".join(heads["colours"])] if heads else []),
        *(["--ensure-on-bed"] if colours else []),
        *(["--load-filament-ids", str(heads["head"])] if heads and not is_3mf else []),   # in a 3MF: at the object
        str(model_path),
    ]
    (work / "command.txt").write_text(" ".join(f'"{c}"' if " " in c else c for c in cmd))

    started = time.time()
    async with SLICE_LOCK:
        code, log_text = await run_orca(cmd, work)
        if not arrange and (code in PATH_CONFLICT or (code != 0 and "Prime tower" in log_text)):
            # the layout of the file leaves no room for the prime tower: let Orca arrange
            arrange = True
            cmd[cmd.index("--arrange") + 1] = "1"
            code, log_text = await run_orca(cmd, work)
    (work / "orca.log").write_text(log_text)

    gcodes = sorted(out.glob("*.gcode")) + sorted(out.glob("*.bgcode"))
    if code != 0 or not gcodes:
        tail = "\n".join(l for l in log_text.splitlines() if l.strip())[-1500:]
        if code in PATH_CONFLICT and heads and heads["tower"]:
            raise HTTPException(422, "Modell und Reinigungsturm stoßen zusammen. Bitte weniger Teile auf die Platte legen oder den Turm ausschalten.")
        if code in PARTLY_INSIDE and arrange and is_3mf:
            raise HTTPException(422, TOO_MANY)
        raise HTTPException(422, f"Orca-Fehler (Code {code}):\n{tail}")

    if len(gcodes) > 1:         # Orca puts what does not fit on a second plate
        raise HTTPException(422, TOO_MANY)

    # Rename to something readable on the printer display
    src = gcodes[0]
    proc_short = re.split(r"\s*@", process)[0]
    fname = f"{safe_name(Path(name).stem, 32)}_{safe_name(proc_short, 16)}{src.suffix}"
    final = work / fname
    shutil.move(str(src), final)
    # Orca without its window writes no display thumbnails: put in the phone's pictures,
    # in the sizes and formats of the printer profile
    if pictures and final.suffix == ".gcode":
        by_size = {(w, h): rgba for w, h, rgba in pictures}
        want = thumbnails.profile_sizes(PROFILES.merged(preset))
        thumbnails.insert(final, [(w, h, f, by_size[(w, h)]) for w, h, f in want if (w, h) in by_size])

    stats = read_statistics(out, final)
    result = {"job": job, "file": fname, "size": final.stat().st_size, "thumbnails": len(pictures),
              "slice_seconds": round(time.time() - started, 1),
              "printer": printer, "process": process, "filament": filament, **stats}
    if colours and done["copies"] > 1:
        result["rearranged"] = arrange          # the app says so: the plate looks different from the file
    (work / "result.json").write_text(json.dumps(result, indent=1))
    return result


MAX_GCODE_BYTES = 300 * 1024 * 1024


def gcode_machine(path: Path) -> str | None:
    """Printer profile the G-code was sliced for (Orca's config block at the end)."""
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 400000))
        tail = f.read().decode("utf-8", "replace")
    m = re.search(r"^; printer_settings_id = (.+)$", tail, re.M)
    return m.group(1).strip() if m else None


def gcode_heads(path: Path) -> list[dict]:
    """Heads a G-code uses and their filament: [{"head": 1, "type": "PLA"}, ...] (Orca's comments at the end)"""
    with open(path, "rb") as f:
        f.seek(max(0, path.stat().st_size - 400000))
        tail = f.read().decode("utf-8", "replace")
    grams = re.search(r"^; filament used \[mm\] = (.+)$", tail, re.M)
    types = re.search(r"^; filament_type = (.+)$", tail, re.M)
    if not grams or not types:
        return []
    kinds = [t.strip().strip('"') for t in types[1].split(";")]
    return [{"head": i + 1, "type": kinds[i] if i < len(kinds) else ""}
            for i, g in enumerate(grams[1].split(",")) if float(g) > 0]


@app.post("/api/gcode")
async def upload_gcode(
    gcode: UploadFile = File(...),
    printer: str = Form(""),
    name: str = Form("modell"),
    process: str = Form(""),
    filament: str = Form(""),
    stats: str = Form("{}"),
):
    """G-code sliced on the phone ("Hier slicen"): kept as a job like /api/slice,
    then /api/jobs/{job}/send passes it on to the printer."""
    p = printer_cfg(printer) if printer else None
    cleanup_jobs()
    job = uuid.uuid4().hex[:12]
    work = jobs_dir() / job
    work.mkdir(parents=True)
    proc_short = re.split(r"\s*@", process)[0] if process else "handy"
    fname = f"{safe_name(Path(name).stem, 32)}_{safe_name(proc_short, 16)}.gcode"
    final = work / fname
    size = 0
    with open(final, "wb") as f:
        while chunk := await gcode.read(1 << 20):
            size += len(chunk)
            if size > MAX_GCODE_BYTES:
                shutil.rmtree(work, ignore_errors=True)
                raise HTTPException(413, "G-Code zu groß")
            f.write(chunk)
    machine = gcode_machine(final)
    if machine is None:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(400, "Keine G-Code-Datei von Orca/Mini-Slicer")
    if p and machine != p["machine"]:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(400, f"G-Code ist für „{machine}“, {p.get('name', printer)} ist „{p['machine']}“")
    try:
        st = json.loads(stats)
    except ValueError:
        st = {}
    result = {"job": job, "file": fname, "size": size, "source": "phone",
              "printer": printer, "process": process, "filament": filament,
              **{k: st.get(k) for k in ("time_s", "weight_g", "length_m", "layers")}}
    (work / "result.json").write_text(json.dumps(result, indent=1))
    return result


def read_statistics(outdir: Path, gcode: Path) -> dict:
    """Print time and filament use. Preferably from Orca's statistics JSON,
    otherwise from the comment block at the end of the G-code."""
    res = {"time_s": None, "weight_g": None, "length_m": None, "layers": None}
    stat_files = list(outdir.glob("*.statistics.json"))
    if stat_files:
        try:
            s = json.loads(stat_files[0].read_text())["summary"]
            res["time_s"] = s.get("time")
            res["weight_g"] = s.get("weight")
            res["layers"] = s.get("layer_count")
            res["length_m"] = round(sum(f.get("length", 0) for f in s.get("filaments", [])) / 1000, 2)
            res["tower_g"] = round(sum((f.get("prime_tower") or {}).get("weight", 0) for f in s.get("filaments", [])), 2)
            res["heads"] = [{"head": f["id"], "weight_g": round(f.get("weight", 0), 2)} for f in s.get("filaments", []) if f.get("length", 0) > 0]
            return res
        except (ValueError, KeyError):
            pass
    if gcode.suffix == ".gcode":
        with open(gcode, "rb") as f:          # the summary is at the end of the file
            f.seek(max(0, gcode.stat().st_size - 60000))
            tail = f.read().decode("utf-8", "replace")
        if m := re.search(r"estimated printing time \(normal mode\) = (.+)", tail):
            res["time_s"] = parse_duration(m.group(1))
        if m := re.search(r"(?:total )?filament used \[g\] = ([\d.]+)", tail):
            res["weight_g"] = float(m.group(1))
        if m := re.search(r"filament used \[mm\] = ([\d.]+)", tail):
            res["length_m"] = round(float(m.group(1)) / 1000, 2)
    return res


def parse_duration(text: str) -> int:
    """'1d 2h 3m 4s' -> seconds"""
    total = 0
    for value, unit in re.findall(r"(\d+)\s*([dhms])", text):
        total += int(value) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[unit]
    return total


def job_file(job: str) -> tuple[Path, dict]:
    if not re.fullmatch(r"[0-9a-f]{12}", job):
        raise HTTPException(400, "Ungültige Job-Nummer")
    work = jobs_dir() / job
    try:
        result = json.loads((work / "result.json").read_text())
    except OSError:
        raise HTTPException(404, "Job nicht gefunden (älter als 24 h?)")
    return work / result["file"], result


@app.get("/api/jobs/{job}/gcode")
async def download_gcode(job: str):
    path, result = job_file(job)
    return FileResponse(path, filename=result["file"], media_type="text/x.gcode")


@app.post("/api/jobs/{job}/send")
async def send_to_printer(job: str, request: Request):
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    start = bool(body.get("print", False))
    path, result = job_file(job)
    if body.get("connection"):
        conn, name = app_connection(body["connection"]), str(body.get("name") or "Drucker")[:60]
        # the app names the profile of that printer; G-code for another one must not get there
        machine = gcode_machine(path)
        if body.get("machine") and machine and machine != body["machine"]:
            raise HTTPException(400, f"G-Code ist für „{machine}“, {name} ist „{body['machine']}“")
    else:
        p = printer_cfg(body.get("printer") or result["printer"])
        if p.get("upload", "none") == "none":
            raise HTTPException(400, f"Für {p.get('name')} ist kein Upload eingerichtet")
        conn, name = cfg_connection(p), p.get("name")
        machine = gcode_machine(path)
        if machine and machine != p["machine"]:
            raise HTTPException(400, f"G-Code ist für „{machine}“, {name} ist „{p['machine']}“")
    try:
        await printers.send(conn, path, start, gcode_heads(path))
    except printers.PrinterError as e:
        raise HTTPException(502, str(e))
    return {"ok": True, "printer": name, "file": path.name, "started": start}


# ======================================================================
#  Self-test: slice a 20 mm cube on every configured printer
# ======================================================================
def cube_stl(size: float = 20.0) -> bytes:
    v = [(x, y, z) for x in (0, size) for y in (0, size) for z in (0, size)]
    faces = [(0, 2, 3), (0, 3, 1), (4, 5, 7), (4, 7, 6), (0, 1, 5), (0, 5, 4),
             (2, 6, 7), (2, 7, 3), (0, 4, 6), (0, 6, 2), (1, 3, 7), (1, 7, 5)]
    out = bytearray(b"cube".ljust(80, b" ") + struct.pack("<I", len(faces)))
    for a, b, c in faces:
        out += struct.pack("<3f", 0, 0, 0)
        for i in (a, b, c):
            out += struct.pack("<3f", *v[i])
        out += b"\0\0"
    return bytes(out)


async def self_test():
    print(f"Orca: {orca_binary()}  vorhanden: {Path(orca_binary()).exists()}")
    for p in PRINTER_INFO:
        print(f"\n== {p['name']}  ({p['machine']})")
        if p["error"]:
            print("   FEHLER:", p["error"])
            continue
        print(f"   {len(p['processes'])} Prozessprofile, {len(p['filaments'])} Filamente")
        print(f"   Standard: {p['default_process']}  |  {p['default_filament']}")

        class FakeUpload:
            file = __import__("io").BytesIO(cube_stl())
        try:
            r = await slice_model(model=FakeUpload, printer=p["id"], process=p["default_process"],
                                  filament=p["default_filament"], supports="profile", brim="profile",
                                  infill="", walls="", name="Testwuerfel",
                                  sets="", thumbs=None, machine="", multi="", copies="")   # called directly: FastAPI fills in no defaults
            t = r["time_s"] or 0
            print(f"   OK: {r['file']}  {int(t // 60)} min  {r['weight_g']} g  ({r['slice_seconds']} s gerechnet)")
        except HTTPException as e:
            print(f"   FEHLER {e.status_code}: {e.detail}")


# ======================================================================
def main():
    global CFG, PROFILES, PRINTER_INFO, MULTI_INFO
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(HERE / "config.toml"))
    ap.add_argument("--test", action="store_true", help="Würfel auf allen Druckern slicen")
    args = ap.parse_args()
    CFG = load_config(Path(args.config))
    PROFILES = build_profile_index()
    PRINTER_INFO, MULTI_INFO = build_printer_info(), build_multi_info()
    if args.test:
        asyncio.run(self_test())
        return

    s = CFG["server"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s["allowed_origins"],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["X-Token", "Content-Type"],
        allow_private_network=True,   # Chrome: page on the internet -> device in the LAN
        max_age=3600,
    )
    app.add_middleware(BaseHTTPMiddleware, dispatch=guard)
    ssl = {}
    if s.get("cert") and s.get("key"):
        ssl = {"ssl_certfile": str(HERE / s["cert"]), "ssl_keyfile": str(HERE / s["key"])}
    uvicorn.run(app, host=s.get("host", "0.0.0.0"), port=s["port"], log_level="info", **ssl)


if __name__ == "__main__":
    main()
