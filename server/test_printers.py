"""Tests printers.py and the API with fake printers (no real printer is contacted).
usage: .venv/bin/python test_printers.py      every line must say OK"""
import asyncio, hashlib, json, re, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import printers
import slicer_server as S

printers.ALLOW_LOOPBACK = True
bad = 0


def ck(ok, text, extra=""):
    global bad
    bad += not ok
    print("OK    " if ok else "FEHLER", text, extra if not ok else "")


class Fake:
    """PrusaLink with HTTP Digest (maker / secret1) and Moonraker in one"""
    prusa = {"printer": {"state": "IDLE", "temp_nozzle": 23.1, "temp_bed": 21.1}}
    job = None
    stats = {"print_stats": {"state": "standby"}, "webhooks": {"state": "ready"}}
    objects = ["gcode_macro PRINT_START", "print_stats"]
    files, started = {}, []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, obj=None, headers=()):
        b = b"" if obj is None else json.dumps(obj).encode()
        self.send_response(code)
        for k, v in headers: self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def digest_ok(self):
        d = dict(re.findall(r'(\w+)="?([^",]+)"?', self.headers.get("Authorization", "")))
        md5 = lambda s: hashlib.md5(s.encode()).hexdigest()
        a1, a2 = md5("maker:Printer API:secret1"), md5(f"{self.command}:{d.get('uri')}")
        want = md5(f"{a1}:{d['nonce']}:{d['nc']}:{d['cnonce']}:{d['qop']}:{a2}") if "qop" in d else md5(f"{a1}:{d.get('nonce')}:{a2}")
        if d.get("response") == want: return True
        self.reply(401, None, [("WWW-Authenticate", 'Digest realm="Printer API", nonce="abc123"')]); return False

    def do_GET(self):
        if self.path.startswith("/api/"):
            if self.digest_ok():
                if self.path == "/api/v1/status": self.reply(200, Fake.prusa)
                elif Fake.job: self.reply(200, Fake.job)
                else: self.reply(204)
        elif self.path.startswith("/printer/objects/query"): self.reply(200, {"result": {"status": Fake.stats}})
        elif self.path == "/printer/objects/list": self.reply(200, {"result": {"objects": Fake.objects}})
        elif self.path.startswith("/server/files/metadata"): self.reply(200, {"result": {"estimated_time": 6000}})
        else: self.reply(404)

    def do_PUT(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.digest_ok():
            Fake.files[self.path] = body
            if self.headers["Print-After-Upload"] == "?1": Fake.started.append(self.path)
            self.reply(201)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Fake.files["moonraker"] = body
        if b'name="print"\r\n\r\ntrue' in body: Fake.started.append("moonraker")
        self.reply(201, {"result": {}})


async def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{srv.server_port}"
    prusa = {"type": "prusalink", "host": host, "user": "maker", "password": "secret1"}
    klip = {"type": "moonraker", "host": host}

    # addresses
    for h in ("8.8.8.8", "http://example.com", "192.168.1.5/x", "http://a:b@192.168.1.5", "file:///etc/passwd", "", "192.168.1.5:99999"):
        try: printers.check_host(h); ck(False, f"Adresse abgelehnt: {h!r}")
        except printers.PrinterError: ck(True, f"Adresse abgelehnt: {h!r}")
    ck(printers.check_host("192.168.178.5") == "http://192.168.178.5", "Heimnetz-Adresse erlaubt")

    # PrusaLink
    st = await printers.status(prusa); ck(st["state"] == "idle" and st["nozzle"] == 23.1, "PrusaLink bereit", st)
    st = await printers.status({**prusa, "password": "falsch"}); ck(st["state"] == "offline" and "Passwort" in st["message"], "falsches Passwort", st)
    Fake.prusa = {"printer": {"state": "PRINTING"}, "job": {"id": 7, "progress": 42.0, "time_remaining": 4320, "time_printing": 3100}}
    Fake.job = {"file": {"name": "BENCHY~1.GCO", "display_name": "benchy.gcode"}}
    st = await printers.status(prusa); ck((st["state"], st["progress"], st["remaining_s"], st["file"]) == ("printing", 42.0, 4320, "benchy.gcode"), "PrusaLink druckt: Prozent, Restzeit, Datei", st)
    f = Path(tempfile.mkdtemp()) / "teil.gcode"; f.write_text("G28\nPRINT_START BED=60\nG1 X1\n")
    try: await printers.send(prusa, f, True); ck(False, "laufender Druck wird nicht ueberschrieben")
    except printers.PrinterError as e: ck("druckt gerade" in str(e), "laufender Druck wird nicht ueberschrieben", e)
    ck(not Fake.started and not Fake.files, "dabei nichts gesendet")
    for s, want in (("FINISHED", "finished"), ("ATTENTION", "error"), ("ERROR", "error"), ("PAUSED", "paused"), ("STOPPED", "idle"), ("BUSY", "busy")):
        Fake.prusa = {"printer": {"state": s}}; st = await printers.status(prusa); ck(st["state"] == want, f"PrusaLink {s} -> {want}", st)
    Fake.prusa, Fake.job = {"printer": {"state": "FINISHED"}}, None
    await printers.send(prusa, f, False); ck("/api/v1/files/usb/teil.gcode" in Fake.files and not Fake.started, "PrusaLink nur hochladen")
    await printers.send(prusa, f, True); ck(Fake.started == ["/api/v1/files/usb/teil.gcode"], "PrusaLink drucken")

    # Moonraker
    Fake.started.clear()
    st = await printers.status(klip); ck(st["state"] == "idle", "Klipper bereit", st)
    Fake.stats = {"print_stats": {"state": "printing", "filename": "a/b c.gcode", "print_duration": 1500}, "display_status": {"progress": 0.25}, "webhooks": {"state": "ready"}}
    st = await printers.status(klip); ck((st["state"], st["progress"], st["remaining_s"], st["file"]) == ("printing", 25.0, 4500, "b c.gcode"), "Klipper druckt: Prozent, Restzeit, Datei", st)
    Fake.stats = {"print_stats": {"state": "error", "message": "Filament leer"}, "webhooks": {"state": "ready"}}
    st = await printers.status(klip); ck(st["state"] == "error" and st["message"] == "Filament leer", "Klipper Fehler mit Text", st)
    Fake.stats = {"print_stats": {}, "webhooks": {"state": "shutdown", "state_message": "Lost communication with MCU\nmehr"}}
    st = await printers.status(klip); ck(st["state"] == "error" and st["message"].startswith("Lost"), "Klipper abgestuerzt", st)
    Fake.stats = {"print_stats": {"state": "complete", "filename": "x.gcode"}, "webhooks": {"state": "ready"}}
    st = await printers.status(klip); ck(st["state"] == "finished", "Klipper fertig", st)
    await printers.send(klip, f, True); ck(Fake.started == ["moonraker"], "Klipper drucken")
    Fake.started.clear(); Fake.files.clear(); Fake.objects = ["gcode_macro START_PRINT"]
    try: await printers.send(klip, f, True); ck(False, "fehlendes Startmakro verhindert den Druck")
    except printers.PrinterError as e: ck("PRINT_START" in str(e) and not Fake.files, "fehlendes Startmakro verhindert den Druck", e)
    st = await printers.status({"type": "moonraker", "host": "127.0.0.1:9"}); ck(st["state"] == "offline", "Drucker aus", st)

    # API
    S.CFG = {"server": {"token": "t", "jobs_dir": tempfile.mkdtemp(), "keep_hours": 24}, "printer":
             [{"id": "c1", "name": "C1", "machine": "Prusa CORE One 0.4 nozzle", "upload": "prusalink", "host": host, "password": "secret1"}]}
    if not any(m.cls is S.BaseHTTPMiddleware for m in S.app.user_middleware): S.app.add_middleware(S.BaseHTTPMiddleware, dispatch=S.guard)
    Fake.prusa, Fake.objects = {"printer": {"state": "IDLE"}}, ["gcode_macro PRINT_START"]
    async with httpx.AsyncClient(transport=httpx.ASGITransport(S.app, client=("127.0.0.1", 1)), base_url="http://s") as x:
        r = await x.post("/api/status", json={"printers": []}); ck(r.status_code == 401, "API ohne Schluessel abgelehnt")
        x.headers["X-Token"] = "t"
        r = (await x.post("/api/status", json={"printers": [{"ref": "a", "id": "c1"}, {"ref": "b", **klip}, {"ref": "c", "type": "prusalink", "host": "1.1.1.1"}]})).json()
        ck((r["a"]["state"], r["b"]["state"], r["c"]["state"]) == ("idle", "finished", "offline"), "API Status fuer mehrere Drucker", r)
        g = b"G28\n; printer_settings_id = Voron 0.1 0.4 nozzle\n"
        j = (await x.post("/api/gcode", files={"gcode": ("a.gcode", g)}, data={"name": "teil", "process": "0.20mm Standard @Voron"})).json()
        r = await x.post(f"/api/jobs/{j['job']}/send", json={"print": True, "connection": prusa, "machine": "Prusa CORE One 0.4 nozzle", "name": "C1"})
        ck(r.status_code == 400 and "Voron" in r.json()["detail"], "G-Code fuer einen anderen Drucker abgelehnt", r.text)
        Fake.started.clear()
        r = await x.post(f"/api/jobs/{j['job']}/send", json={"print": True, "connection": klip, "machine": "Voron 0.1 0.4 nozzle", "name": "V0"})
        ck(r.status_code == 200 and r.json()["started"] and Fake.started == ["moonraker"], "API druckt mit den Angaben aus der App", r.text)
        r = await x.post("/api/gcode", files={"gcode": ("a.gcode", g)}, data={"printer": "c1"}); ck(r.status_code == 400, "config.toml: falscher Drucker abgelehnt")
    print("Alles in Ordnung." if not bad else f"{bad} Fehler.")

asyncio.run(main())
raise SystemExit(bad > 0)
