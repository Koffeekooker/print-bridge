"""
Talks to the printers: status, upload, start. PrusaLink (Prusa) and Moonraker (Klipper).

The app cannot do this itself: a browser may only read answers that carry CORS headers, and the
PrusaLink of Prusa's firmware sends none (OPTIONS -> 405). So the phone asks the Orca server.

A connection is a dict {type: "prusalink"|"moonraker", host, user, password, api_key}. It comes from
config.toml or with the request from the app (then it is only used, never stored or logged).
"""

from __future__ import annotations

import os
import asyncio
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx


ALLOW_LOOPBACK = os.environ.get("PRINT_BRIDGE_TEST_LOOPBACK") == "1"      # only for the tests with fake printers


class PrinterError(Exception):
    """Text for the user."""


def check_host(host: str) -> str:
    """'192.168.1.5', 'voron.local:7125', 'http://…' -> base URL. Only addresses in the home network:
    the app may name any host, and the server must not become a proxy into the internet."""
    host = str(host or "").strip()
    if not host:
        raise PrinterError("Keine Adresse eingetragen")
    u = urlsplit(host if "://" in host else "http://" + host)
    try:
        port = u.port
    except ValueError:
        port = -1
    if u.scheme not in ("http", "https") or not u.hostname or port == -1 or u.username \
            or u.path not in ("", "/") or u.query or u.fragment:
        raise PrinterError(f"Ungültige Adresse „{host[:60]}“")
    try:
        addrs = {a[4][0] for a in socket.getaddrinfo(u.hostname, port or 80, type=socket.SOCK_STREAM)}
    except OSError:
        raise PrinterError(f"Adresse „{u.hostname}“ nicht gefunden")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_private or ip.is_unspecified or ip.is_multicast or (ip.is_loopback and not ALLOW_LOOPBACK):
            raise PrinterError("Nur Drucker im Heimnetz sind erlaubt")
    return f"{u.scheme}://{u.netloc}"


_auth: dict[tuple, httpx.DigestAuth] = {}      # reused, so not every request needs a 401 round trip


def _prusa_auth(c: dict) -> dict:
    if c.get("password"):
        key = (c["host"], c.get("user") or "maker", c["password"])
        if len(_auth) > 50:
            _auth.clear()
        return {"auth": _auth.setdefault(key, httpx.DigestAuth(key[1], key[2]))}
    return {"headers": {"X-Api-Key": c["api_key"]}} if c.get("api_key") else {}


def _klipper_headers(c: dict) -> dict:
    return {"X-Api-Key": c["api_key"]} if c.get("api_key") else {}


def _check(r: httpx.Response):
    if r.status_code in (401, 403):
        raise PrinterError("Anmeldung abgelehnt – Benutzer und Passwort prüfen")
    if r.status_code >= 400:
        raise PrinterError(f"Drucker meldet {r.status_code}: {r.text[:200]}")


# ----------------------------------------------------------------------
#  Status: {state, progress, remaining_s, file, message, nozzle, bed}
#  state: idle | busy | printing | paused | finished | error
# ----------------------------------------------------------------------
PRUSA_STATES = {"IDLE": "idle", "READY": "idle", "BUSY": "busy", "PRINTING": "printing", "PAUSED": "paused",
                "FINISHED": "finished", "STOPPED": "idle", "ERROR": "error", "ATTENTION": "error"}
KLIPPER_STATES = {"standby": "idle", "printing": "printing", "paused": "paused",
                  "complete": "finished", "cancelled": "idle", "error": "error"}


def prusa_status(status: dict, job: dict | None) -> dict:
    p, j = status.get("printer") or {}, status.get("job") or {}
    st = PRUSA_STATES.get(p.get("state"), "busy")
    out = {"state": st, "nozzle": p.get("temp_nozzle"), "bed": p.get("temp_bed")}
    if st == "error":
        out["message"] = (p.get("status_printer") or {}).get("message") or \
            ("Eingriff am Drucker nötig" if p.get("state") == "ATTENTION" else "Fehler am Drucker")
    if st in ("printing", "paused", "error") and j.get("progress") is not None:
        out["progress"] = round(float(j["progress"]), 1)
        if (j.get("time_remaining") or -1) >= 0:
            out["remaining_s"] = int(j["time_remaining"])
    f = (job or {}).get("file") or {}
    if st != "idle" and (f.get("display_name") or f.get("name")):
        out["file"] = f.get("display_name") or f.get("name")
    return out


def klipper_status(s: dict, estimated: float | None) -> dict:
    ps, hook = s.get("print_stats") or {}, s.get("webhooks") or {}
    out = {"nozzle": (s.get("extruder") or {}).get("temperature"), "bed": (s.get("heater_bed") or {}).get("temperature")}
    if hook.get("state", "ready") != "ready":
        msg = (hook.get("state_message") or "Klipper ist nicht bereit").strip().split("\n")[0]
        return {**out, "state": "busy" if hook["state"] == "startup" else "error", "message": msg}
    st = KLIPPER_STATES.get(ps.get("state"), "busy")
    out["state"] = st
    if st != "idle" and ps.get("filename"):
        out["file"] = Path(ps["filename"]).name
    if st == "error":
        out["message"] = ps.get("message") or "Fehler am Drucker"
    if st in ("printing", "paused"):
        # M73 of the slicer (display_status) knows the time best, else the position in the file
        frac = (s.get("display_status") or {}).get("progress") or (s.get("virtual_sdcard") or {}).get("progress") or 0
        out["progress"] = round(frac * 100, 1)
        done = ps.get("print_duration") or 0
        if estimated and estimated > done:
            out["remaining_s"] = int(estimated - done)
        elif frac > 0.02 and done:
            out["remaining_s"] = int(done / frac - done)
    return out


def klipper_heads(cfg: dict | None) -> list[dict] | None:
    """What is loaded on the heads of a Snapmaker U1 (Klipper object print_task_config), by tool number of
    the G-code. "mapped": the printer would use another head for this tool (extruder_map_table)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("filament_exist"), list):
        return None

    def at(key, i, default=""):
        v = cfg.get(key)
        return v[i] if isinstance(v, list) and i < len(v) else default
    out = []
    for i, there in enumerate(cfg["filament_exist"]):
        kind = str(at("filament_type", i))
        clean = lambda v: "" if str(v).upper() == "NONE" else str(v)
        h = {"loaded": bool(there) and bool(clean(kind)), "mapped": at("extruder_map_table", i, i) != i}
        if h["loaded"]:
            h.update(type=kind, vendor=clean(at("filament_vendor", i)), sub=clean(at("filament_sub_type", i)),
                     color="#" + str(at("filament_color_rgba", i, "FFFFFF"))[:6].upper())
        out.append(h)
    return out


def check_heads(reported: list[dict] | None, used: list[dict]):
    """Raises PrinterError if the G-code would print with an empty head or the wrong material."""
    for u in used if reported else []:
        n = u["head"]
        h = reported[n - 1] if n <= len(reported) else {"loaded": False}
        if not h["loaded"]:
            raise PrinterError(f"Kopf {n} ist leer")
        if h.get("mapped"):
            raise PrinterError(f"Am Drucker ist Kopf {n} auf einen anderen Kopf umgelegt. Bitte die Zuordnung am Drucker zurücksetzen")
        if u["type"] and h["type"].upper() != u["type"].upper():
            raise PrinterError(f"Kopf {n}: gesliced für {u['type']}, geladen ist {h['type']}")


async def status(c: dict) -> dict:
    """Never raises: an unreachable printer is an answer, too."""
    try:
        base = await asyncio.to_thread(check_host, c.get("host"))
        async with httpx.AsyncClient(timeout=httpx.Timeout(6, connect=3)) as x:
            if c.get("type") == "prusalink":
                kw = _prusa_auth(c)
                r = await x.get(base + "/api/v1/status", **kw)
                _check(r)
                s, job = r.json(), None
                if s.get("job") or (s.get("printer") or {}).get("state") not in ("IDLE", "READY"):
                    rj = await x.get(base + "/api/v1/job", **kw)
                    job = rj.json() if rj.status_code == 200 else None
                return prusa_status(s, job)
            if c.get("type") == "moonraker":
                h = _klipper_headers(c)
                r = await x.get(base + "/printer/objects/query?print_stats&display_status&virtual_sdcard"
                                       "&webhooks&extruder&heater_bed&print_task_config", headers=h)
                if r.status_code == 503:
                    return {"state": "error", "message": "Klipper läuft nicht"}
                _check(r)
                s, est = r.json()["result"]["status"], None
                ps = s.get("print_stats") or {}
                if ps.get("state") in ("printing", "paused") and ps.get("filename"):
                    m = await x.get(base + "/server/files/metadata?filename=" + quote(ps["filename"]), headers=h)
                    est = m.json()["result"].get("estimated_time") if m.status_code == 200 else None
                heads = klipper_heads(s.get("print_task_config"))
                return {**klipper_status(s, est), **({"heads": heads} if heads else {})}
        return {"state": "none"}
    except PrinterError as e:
        return {"state": "offline", "message": str(e)}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return {"state": "offline", "message": "Drucker nicht erreichbar"}


# ----------------------------------------------------------------------
#  Upload and start
# ----------------------------------------------------------------------
MACRO = re.compile(rb"^(PRINT_START|START_PRINT)\b", re.M)


async def send(c: dict, path: Path, start: bool, used: list[dict] | None = None):
    """Uploads the G-code; start=True prints it at once. used: heads the G-code needs (gcode_heads).
    Raises PrinterError."""
    base = await asyncio.to_thread(check_host, c.get("host"))
    if start:
        now = await status(c)
        if now["state"] == "offline":
            raise PrinterError(now["message"])
        if now["state"] in ("printing", "paused", "busy", "error"):
            raise PrinterError({"printing": "Der Drucker druckt gerade", "paused": "Der Druck ist pausiert",
                                "busy": "Der Drucker ist beschäftigt"}.get(now["state"]) or now.get("message", "Fehler am Drucker"))
        check_heads(now.get("heads"), used or [])
    data = await asyncio.to_thread(path.read_bytes)
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=8)) as x:
        try:
            if c.get("type") == "prusalink":
                # PrusaLink v1: PUT the raw file onto the USB stick
                kw = _prusa_auth(c)
                h = {**kw.pop("headers", {}), "Content-Type": "text/x.gcode", "Overwrite": "?1",
                     "Print-After-Upload": "?1" if start else "?0"}
                r = await x.put(f"{base}/api/v1/files/usb/{quote(path.name)}", content=data, headers=h, **kw)
            elif c.get("type") == "moonraker":
                h = _klipper_headers(c)
                m = MACRO.search(data[:400000])
                if start and m:
                    # A start macro the printer does not have would be skipped: printing cold and unhomed
                    name = m.group(1).decode()
                    o = await x.get(base + "/printer/objects/list", headers=h)
                    _check(o)
                    have = {n.lower() for n in o.json()["result"]["objects"]}
                    if f"gcode_macro {name}".lower() not in have:
                        raise PrinterError(f"In der printer.cfg fehlt das Makro {name}")
                r = await x.post(f"{base}/server/files/upload", headers=h,
                                 files={"file": (path.name, data, "application/octet-stream")},
                                 data={"root": "gcodes", "print": "true" if start else "false"})
            else:
                raise PrinterError("Kein Anschluss eingetragen")
        except httpx.HTTPError as e:
            raise PrinterError(f"Drucker nicht erreichbar: {type(e).__name__}")
    _check(r)
