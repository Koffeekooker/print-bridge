#!/usr/bin/env python3
"""App test of the Print Bridge with the Mini-Slicer: run after every publish-print-bridge.sh,
before committing. Uses Google Chrome without a window and the real app files of this repository.

  - the app is served like GitHub Pages: plain files, no COOP/COEP headers
  - the Print Bridge service (server/slicer_server.py) runs with a test configuration,
    the CORE One is a stand-in for PrusaLink that only stores what it receives
  - nothing leaves the Mac; everything runs on 127.0.0.1 and is stopped at the end

What is checked (each line OK / FEHLER, exit code = number of failures):
  service worker + cross-origin isolation, loading a model through the file dialog, the sheet
  "Slicen" with "Hier slicen" and "Am Server slicen", slicing on the phone (same moves as OrcaSlicer,
  thumbnails, no request to the outside), preview, sending + printing via the Mac, the same
  settings sliced on the Mac (same moves), a printer only the Mac knows, slicing offline.

usage: slicer/web/app-test.sh [MODEL.stl]   (the .sh sets up the Python environment once)
"""
import asyncio, http.server, json, os, re, socket, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]                  # print-bridge
TESTS = Path(os.path.expanduser('~/Projekte/slicer-tests'))
MODEL = Path(sys.argv[1]) if len(sys.argv) > 1 else TESTS / 'parts' / 'cube20.stl'
REFERENCE = TESTS / 'reference' / 'cube20'                  # Orca 2.5.3 G-code, phone start values
CHROME = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
failures = 0


def check(ok, text, detail=''):
    global failures
    failures += 0 if ok else 1
    print(f"{'OK     ' if ok else 'FEHLER '} {text}{(' – ' + str(detail)) if detail else ''}", flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def static_server(port):
    """The repository's parent folder, like koffeekooker.github.io/<repo>/ (no COOP/COEP)."""
    Quiet.extensions_map['.wasm'] = 'application/wasm'
    Quiet.extensions_map['.js'] = 'text/javascript'
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port),
                                          lambda *a, **kw: Quiet(*a, directory=str(REPO.parent), **kw))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class PrusaLink(http.server.BaseHTTPRequestHandler):
    received = []
    status = {'printer': {'state': 'IDLE'}}

    # the same stand-in is a Snapmaker U1 for Moonraker's paths: what is on its four heads
    u1 = {'filament_vendor': ['Generic'] * 3 + ['NONE'], 'filament_type': ['PLA'] * 3 + ['NONE'], 'filament_sub_type': [''] * 3 + ['NONE'],
          'filament_color_rgba': ['000000FF', 'D81B60FF', 'FFFFFFFF', 'FFFFFFFF'], 'filament_exist': [True, True, True, False],
          'extruder_map_table': [0, 1, 2, 3]}
    uploads = []

    def reply(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        data = self.rfile.read(int(self.headers['Content-Length']))
        PrusaLink.uploads.append({'bytes': len(data), 'print': b'name="print"\r\n\r\ntrue' in data})
        self.reply({'result': {}})

    def do_GET(self):
        if self.path.startswith('/printer/objects/query'):
            self.reply({'result': {'status': {'print_stats': {'state': 'standby'}, 'webhooks': {'state': 'ready'}, 'print_task_config': PrusaLink.u1}}})
            return
        if self.path == '/printer/objects/list':
            self.reply({'result': {'objects': ['gcode_macro PRINT_START']}})
            return
        data = json.dumps(PrusaLink.status).encode() if self.path == '/api/v1/status' else b''
        self.send_response(200 if data else 204)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_PUT(self):
        data = self.rfile.read(int(self.headers['Content-Length']))
        PrusaLink.received.append({'path': self.path, 'bytes': len(data), 'key': self.headers.get('X-Api-Key'),
                                   'print': self.headers.get('Print-After-Upload')})
        self.send_response(201)
        self.end_headers()

    def log_message(self, *a):
        pass


def start_service(tmp, app_origin, mock_port):
    port = free_port()
    profiles = Path(os.path.expanduser('~/Projekte/orca-2.5.3/resources/profiles'))
    cfg = tmp / 'config.toml'
    cfg.write_text(f'''[server]
host = "127.0.0.1"
port = {port}
token = "apptest"
cert = ""
key = ""
jobs_dir = "{tmp / 'jobs'}"
allowed_origins = ["{app_origin}"]
profile_dirs = ["{profiles}"]

[[printer]]
id = "coreone"
name = "CORE One"
machine = "Prusa CORE One 0.4 nozzle"
upload = "prusalink"
host = "127.0.0.1:{mock_port}"
api_key = "APPTEST"

[[printer]]
id = "miniis"
name = "Prusa MINI IS"
machine = "Prusa MINIIS 0.4 nozzle"
upload = "none"

[[printer]]
id = "u1"
name = "Snapmaker U1"
machine = "Snapmaker U1 (0.4 nozzle)"
upload = "moonraker"
host = "127.0.0.1:{mock_port}"
''')
    proc = subprocess.Popen([sys.executable, str(REPO / 'server' / 'slicer_server.py'), '--config', str(cfg)],
                            stdout=open(tmp / 'service.log', 'w'), stderr=subprocess.STDOUT,
                            env={**os.environ, 'PRINT_BRIDGE_TEST_LOOPBACK': '1'})      # the stand-in printer runs on 127.0.0.1
    for _ in range(50):
        try:
            socket.create_connection(('127.0.0.1', port), 0.2).close()
            return proc, f'http://127.0.0.1:{port}'
        except OSError:
            time.sleep(0.2)
    raise RuntimeError('Print Bridge service did not start: ' + (tmp / 'service.log').read_text()[-500:])


def moves(text):
    """G-code without comments, header, thumbnails and the settings block at the end."""
    text = re.sub(r'; THUMBNAIL_BLOCK_START.*?; THUMBNAIL_BLOCK_END\n', '', text, flags=re.S)
    text = text.split('; CONFIG_BLOCK_START')[0]
    return [l.split(';')[0].rstrip() for l in text.splitlines() if l and not l.startswith(';')]


async def main():
    from playwright.async_api import async_playwright
    tmp = Path(tempfile.mkdtemp(prefix='pb-apptest-'))
    web_port, mock_port = free_port(), free_port()
    web = static_server(web_port)
    origin = f'http://127.0.0.1:{web_port}'
    url = f'{origin}/{REPO.name}/'
    mock = http.server.ThreadingHTTPServer(('127.0.0.1', mock_port), PrusaLink)
    threading.Thread(target=mock.serve_forever, daemon=True).start()
    service, service_url = start_service(tmp, origin, mock_port)
    print(f'App {url}, Dienst {service_url}, Modell {MODEL.name}')
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(executable_path=CHROME, headless=True)
            ctx = await browser.new_context(viewport={'width': 412, 'height': 900}, locale='de-DE',
                                            accept_downloads=True)
            await ctx.add_init_script("localStorage.setItem('stlviewer.test', '1')")   # opens the test hook of the app
            page = await ctx.new_page()
            errors, requests = [], []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: m.type == 'error' and errors.append(m.text))
            page.on('request', lambda r: requests.append(r.url))

            async def load_model():
                await page.evaluate('document.getElementById("splash")?.classList.add("hide")')
                await page.set_input_files('#fileInput', str(MODEL))
                await page.wait_for_function('!document.getElementById("bPrint").disabled', timeout=30000)

            async def open_print():
                await page.click('#bPrint')
                await page.wait_for_selector('#lsSlice, #lsAgain', state='attached', timeout=20000)
                await page.wait_for_timeout(300)
                if await page.is_visible('#lsAgain'):            # an earlier result is still shown
                    await page.click('#lsAgain')
                await page.wait_for_selector('#lsSlice', state='visible', timeout=20000)


            async def structure():
                """opens the line "Struktur" (walls, infill, brim …)"""
                if not await page.is_visible('#lsWalls'): await page.click('#lsStruct')

            async def slice_here():
                if await page.is_visible('#lsResult'):
                    await page.click('#lsAgain')
                await page.click('#lsSlice')
                try:
                    await page.wait_for_selector('#lsResult', state='visible', timeout=240000)
                except Exception:
                    print('Slicen ohne Ergebnis. Menü:', (await page.inner_text('#printLocal'))[-600:].replace('\n', ' | '), '| Konsole:', errors[:5])
                    raise
                await page.evaluate("document.getElementById('lsDetails').open = true")
                return await page.inner_text('#lsResTable') + '\n' + await page.inner_text('#lsSum')

            # 1. service worker: slicer cached, page isolated after the first reload
            await page.goto(url)
            await page.wait_for_function('navigator.serviceWorker.controller !== null || '
                                         'navigator.serviceWorker.ready.then(() => false)', timeout=60000)
            keys = []
            for _ in range(240):
                keys = await page.evaluate('caches.keys()')
                if any(k.startswith('printbridge.slicer-') for k in keys) and \
                        await page.evaluate('navigator.serviceWorker.controller !== null'):
                    break
                await asyncio.sleep(0.5)
            check(any(k.startswith('printbridge.slicer-') for k in keys), 'Slicer im Offline-Speicher', keys)
            await page.evaluate(f"localStorage.setItem('printbridge.slicer', JSON.stringify("
                                f"{{url: '{service_url}', token: 'apptest', last: {{}}, where: 'local'}}))")
            await page.reload()
            await page.wait_for_timeout(1500)
            check(await page.evaluate('self.crossOriginIsolated'), 'Seite isoliert (COOP/COEP vom Service Worker)')

            # 6c. version 1.1: second printer, profiles, infill pictures, brim, rotation (Mac connected again)
            await page.evaluate(f"localStorage.setItem('printbridge.slicer', JSON.stringify("
                                f"{{url: '{service_url}', token: 'apptest', last: {{}}, where: 'local'}}))")
            await page.reload()
            await page.wait_for_timeout(1500)
            await load_model()
            await open_print()
            await page.wait_for_timeout(1000)                # printers of the Mac arrive in the background
            procs = await page.eval_on_selector_all('#lsProc option', 'o => o.map(x => x.textContent)')
            pats = await page.eval_on_selector_all('#lsPat option', 'o => o.map(x => x.value)') + [await page.locator('#lsPatIc svg').count()]
            brims = await page.eval_on_selector_all('#lsBrim option', 'b => b.map(x => x.textContent)')
            closed = (await page.is_visible('#lsWalls'), await page.inner_text('#lsStructSum'), await page.evaluate("document.getElementById('lsStruct').classList.contains('changed')"))
            await structure()
            gap_hidden = not await page.is_visible('#lsGapRow')
            await page.select_option('#lsBrim', '3')
            gap_shown = await page.is_visible('#lsGapRow')
            opened = (await page.inner_text('#lsStructSum'), await page.evaluate("document.getElementById('lsStruct').classList.contains('changed')"))
            await page.select_option('#lsBrim', '0')
            check(closed == (False, '3 Wände · 5/4 · 15 % · ohne Brim', False) and opened == ('3 Wände · 5/4 · 15 % · Brim 3 mm', True),
                  'Zeile „Struktur“: zugeklappt, Zusammenfassung stimmt, geänderte Werte orange', f'{closed} {opened}')
            check(procs == ['0.10mm FAST DETAIL', '0.15mm STRUCTURAL', '0.15mm SPEED', '0.20mm STRUCTURAL', '0.20mm SPEED']
                  and pats == ['crosshatch', 'gyroid', 'adaptivecubic', 1] and brims == ['Aus', '3 mm', '5 mm', '10 mm']
                  and gap_hidden and gap_shown, 'Einstellungen 1.1 (Profile, Muster mit Bild, Brim mit Abstand)',
                  f'{procs} {pats} {brims} Abstand {gap_hidden}/{gap_shown}')
            # bed temperature: shown from the filament profile, typed in, back to the profile
            await page.select_option('#lsFil', 'Generic PETG')
            await page.wait_for_timeout(500)
            shown = (await page.input_value('#lsBedF'), await page.input_value('#lsBedO'))
            await page.fill('#lsBedF', '90')
            await page.press('#lsBedF', 'Enter')
            hand = await page.inner_text('#lsBedHint')
            table = await slice_here()
            used = re.search(r'Bett[^\n]*\t([^\n]*)', table)
            await page.click('#lsLoad')                       # "Profil laden" (1.2): back to the profile values
            await page.wait_for_timeout(500)
            back = (await page.input_value('#lsBedF'), 'von Hand' in await page.inner_text('#lsBedHint'))
            check(shown == ('85', '85') and 'von Hand' in hand and used and used[1] == '90 / 85 °C' and back == ('85', False),
                  'Betttemperatur PETG aus dem Profil, von Hand 90 °C, zurück zum Profil',
                  f'Profil {shown}, Ergebnis {used[1] if used else "–"}, zurück {back}')
            await page.select_option('#lsFil', 'Generic PLA')
            await page.select_option('#lsPrn', 'coreonel_hf')
            procs = await page.eval_on_selector_all('#lsProc option', 'o => o.map(x => x.textContent)')
            check(await page.input_value('#lsProc') == '0.20mm SPEED @CORE One L HF 0.4' and len(procs) == 5,
                  'CORE One L HF: Druckprofile', procs)
            table = await slice_here()
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gfile = tmp / (await d.value).suggested_filename
            await (await d.value).save_as(gfile)
            gl = gfile.read_text()
            ref_l = sorted((TESTS / 'reference' / 'cube20-l').glob('*.gcode'))
            same = bool(ref_l) and moves(ref_l[0].read_text()) == moves(gl)
            prn = '; printer_settings_id = Prusa CORE One L HF 0.4 nozzle' in gl
            check(same and prn, 'CORE One L HF: gleiche Bewegungen wie OrcaSlicer 2.5.3',
                  f'{gfile.name}, Bewegungen gleich {same}, Druckerprofil {prn}')
            await page.click('#lsSend')                       # no such printer yet: offers to set one up
            offer = await page.evaluate("[...document.querySelectorAll('#dlgButtons button')].map(b => b.dataset.id).join()")
            await page.click('#dlgButtons [data-id="cancel"]')
            await page.click('#lsAgain')
            await page.click('#lsMac')                        # the server slices it although config.toml does not name it
            await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gfile = tmp / ('l-mac-' + (await d.value).suggested_filename)
            await (await d.value).save_as(gfile)
            check(offer == 'cancel,add' and moves(gfile.read_text()) == moves(gl),
                  'CORE One L HF fehlt in config.toml: Am Server slicen geht (gleiche Bewegungen), Drucken bietet Einrichten an', offer)
            # block 5: MINI IS is one of the slicer's own printers (and in the Mac test config, so not "nur Server")
            choices = await page.eval_on_selector_all('#lsPrn option', 'o => o.map(x => x.value)')
            await page.select_option('#lsPrn', 'miniis')
            await page.wait_for_timeout(300)
            table = await slice_here()
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gfile = tmp / (await d.value).suggested_filename
            await (await d.value).save_as(gfile)
            gm = gfile.read_text()
            ref_m = sorted((TESTS / 'reference' / 'cube20-miniis').glob('*.gcode'))
            same = bool(ref_m) and moves(ref_m[0].read_text()) == moves(gm)
            prn = '; printer_settings_id = Prusa MINIIS 0.4 nozzle' in gm
            thumbs = re.findall(r'^; thumbnail(?:_QOI|_PNG)? begin (\d+x\d+)', gm, re.M)
            mac_ok = not await page.is_disabled('#lsMac')
            check(same and prn and thumbs == ['16x16', '220x124', '200x240', '640x480'] and mac_ok
                  and len([c for c in choices if not c.startswith('mac:')]) == 7 and 'mac:miniis' not in choices,
                  'MINI IS: eigener Drucker, gleiche Bewegungen wie OrcaSlicer 2.5.3, Vorschaubilder des MINI, Am Server slicen möglich',
                  f'{gfile.name}, Bewegungen gleich {same}, Druckerprofil {prn}, Bilder {thumbs}, Mac {mac_ok}, Liste {choices}')
            # version 26: MK3.9S (own profile derived from the MK4S) and Voron 0, here and on the server
            async def gcode_of(button):
                if await page.is_visible('#lsResult'):
                    await page.click('#lsAgain')
                await page.click(button)
                await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
                async with page.expect_download() as d:
                    await page.click('#lsDownload')
                f = tmp / f'{time.time()}.gcode'
                await (await d.value).save_as(f)
                return f.read_text()
            for key, preset, must in (('mk39s', 'Prusa MK3.9S 0.4 nozzle', 'M862.3 P "MK3.9S"'), ('voron0', 'Voron 0.1 0.4 nozzle', 'PRINT_START EXTRUDER=')):
                await page.select_option('#lsPrn', key)
                await page.wait_for_timeout(300)
                a, b = await gcode_of('#lsSlice'), await gcode_of('#lsMac')
                ok = [must in g and f'; printer_settings_id = {preset}' in g for g in (a, b)]
                check(all(ok) and moves(a) == moves(b), f'{preset}: hier und am Server gleiche Bewegungen, richtiges Druckerprofil',
                      f'{ok}, {len(moves(a))} / {len(moves(b))} Zeilen, gleich {moves(a) == moves(b)}')
            await page.select_option('#lsPrn', 'coreone')
            await page.click('#bPrint')                       # close the print sheet
            await page.wait_for_timeout(300)
            # rotation: 45° about Z turns the 20 mm cube into 28.3 x 28.3 mm, Z− turns it back
            await page.click('#bOrient')
            await page.click('[data-rstep="45"]')
            await page.click('[data-rot="z"][data-dir="1"]')
            d45 = await page.inner_text('#dims')
            await page.click('[data-rot="z"][data-dir="-1"]')
            d0 = await page.inner_text('#dims')
            await page.fill('#rotFree', '30')
            await page.press('#rotFree', 'Enter')
            free_on = await page.eval_on_selector('#rotFree', 'e => e.classList.contains("on")')
            await page.click('[data-rstep="90"]')
            check('X 28,3 · Y 28,3' in d45 and 'X 20,0 · Y 20,0' in d0 and free_on, 'Drehen um 45° und zurück, freier Winkel',
                  f'{d45.splitlines()[0]} → {d0.splitlines()[0]}')
            await page.click('#bOrient')

            # 6d. version 1.2
            await open_print()
            await page.select_option('#lsPrn', 'coreone')
            await page.select_option('#lsFil', 'Generic PETG')
            await page.wait_for_timeout(500)
            # nozzle temperature: from the filament profile, typed in, same G-code here and on the Mac
            noz = (await page.input_value('#lsNozF'), await page.input_value('#lsNozO'))
            nf, no = int(noz[0]) + 5, int(noz[1]) + 3
            await page.fill('#lsNozF', str(nf))
            await page.press('#lsNozF', 'Enter')
            await page.fill('#lsNozO', str(no))
            await page.press('#lsNozO', 'Enter')
            noz_hint = await page.inner_text('#lsNozHint')
            table = await slice_here()
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gn_here = tmp / ('noz-here-' + (await d.value).suggested_filename)
            await (await d.value).save_as(gn_here)
            await page.click('#lsAgain')
            await page.click('#lsMac')
            await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gn_mac = tmp / ('noz-mac-' + (await d.value).suggested_filename)
            await (await d.value).save_as(gn_mac)
            tn_here, tn_mac = gn_here.read_text(), gn_mac.read_text()
            cfg = lambda t: (re.search(r'^; nozzle_temperature_initial_layer = (\d+)', t, re.M), re.search(r'^; nozzle_temperature = (\d+)', t, re.M))
            ch, cm = cfg(tn_here), cfg(tn_mac)
            m104 = re.findall(r'^M10[49] S(\d+)', tn_here.split('; CONFIG_BLOCK_START')[0], re.M)
            check(all(x.isdigit() for x in noz) and 'von Hand' in noz_hint and ch[0] and cm[0] and (ch[0][1], ch[1][1]) == (str(nf), str(no))
                  and (cm[0][1], cm[1][1]) == (str(nf), str(no)) and str(nf) in m104 and moves(tn_here) == moves(tn_mac),
                  f'Düsentemperatur PETG aus dem Profil, von Hand {nf} / {no} °C: im G-Code, hier und am Mac gleich',
                  f'Profil {noz}, hier {ch[0][1] if ch[0] else "–"}/{ch[1][1] if ch[1] else "–"}, Mac {cm[0][1] if cm[0] else "–"}/{cm[1][1] if cm[1] else "–"}, M104/M109 {sorted(set(m104))}')
            # "Profil laden" resets everything that was changed
            await structure()
            await page.select_option('#lsInfill', '30')
            await page.select_option('#lsBrim', '5')
            await page.click('#lsLoad')
            await page.wait_for_timeout(600)
            reset = (await page.input_value('#lsInfill'), await page.input_value('#lsNozF'), await page.input_value('#lsNozO'),
                     await page.is_visible('#lsGapRow'))
            check(reset == ('15', noz[0], noz[1], False), 'Profil laden setzt Infill, Brim und Düsentemperatur zurück', reset)
            # question when switching with changed values; none without
            await page.select_option('#lsInfill', '30')
            await page.select_option('#lsFil', 'Generic PLA')
            await page.wait_for_selector('#dialog.show', timeout=3000)
            ask_ids = await page.evaluate("[...document.querySelectorAll('#dlgButtons button')].map(b => b.dataset.id).join()")
            await page.click('#dlgButtons [data-id="no"]')
            kept = (await page.input_value('#lsFil'), await page.input_value('#lsInfill'))
            await page.select_option('#lsFil', 'Generic PLA')
            await page.wait_for_selector('#dialog.show', timeout=3000)
            await page.click('#dlgButtons [data-id="ok"]')
            await page.wait_for_timeout(600)
            after = (await page.input_value('#lsFil'), await page.input_value('#lsInfill'), await page.input_value('#lsNozF'))
            await page.select_option('#lsFil', 'Generic PETG')
            await page.wait_for_timeout(300)
            no_ask = not await page.is_visible('#dialog.show') and await page.input_value('#lsFil') == 'Generic PETG'
            check(ask_ids == 'ok,no' and kept == ('Generic PETG', '30') and after[:2] == ('Generic PLA', '15')
                  and after[2].isdigit() and after[2] != noz[0] and no_ask,
                  'Wechsel des Filaments mit geänderten Werten fragt nach (Abbrechen behält, Verwerfen lädt das Profil), ohne Änderung nicht',
                  f'{ask_ids}, {kept}, {after}, ohne Rückfrage {no_ask}')
            await page.select_option('#lsFil', 'Generic PLA')
            # nothing is kept: a new model and a restart give the profile values
            await structure()
            await page.select_option('#lsWalls', '5')
            await page.select_option('#lsInfill', '40')
            await page.click('#bPrint'); await page.wait_for_timeout(300)
            await page.evaluate('document.getElementById("splash")?.classList.add("hide")')
            await page.set_input_files('#fileInput', str(MODEL))     # same file again = a new load (the rotated one is dirty: ask)
            await page.wait_for_selector('#dialog.show', timeout=5000)
            await page.click('#dlgButtons [data-id="discard"]')
            await page.wait_for_timeout(800)
            await open_print()
            fresh = (await page.input_value('#lsWalls'), await page.input_value('#lsInfill'))
            await structure()
            await page.select_option('#lsWalls', '6')
            await page.reload()
            await page.wait_for_timeout(1500)
            await load_model()
            await open_print()
            saved = await page.evaluate("localStorage.getItem('printbridge.minislicer')")
            restart = (await page.input_value('#lsWalls'), await page.input_value('#lsInfill'))
            check(fresh == ('3', '15') and restart == ('3', '15') and '"walls"' not in saved and '"infill"' not in saved,
                  'Neues Modell und Neustart: wieder Profilwerte, geänderte Werte nicht gespeichert', f'neues Modell {fresh}, Neustart {restart}')
            # one row: the choices stand next to each other at 412 and 360 px
            rows = {}
            for w in (412, 360):
                await page.set_viewport_size({'width': w, 'height': 900})
                await page.wait_for_timeout(300)
                await structure()
                await page.select_option('#lsBrim', '3')             # shows the distance of the brim, too
                rows[w] = await page.evaluate("""() => {
                    const g = document.querySelector('#printLocal .ng'), bad = [];
                    for (const e of g.querySelectorAll('.seg, .lsF, .lsS')) if (e.offsetParent) {
                      const k = [...e.children].filter(c => c.offsetParent).map(c => c.getBoundingClientRect()), r = e.getBoundingClientRect();
                      const mid = k.map(b => b.top + b.height / 2);
                      if (Math.max(...mid) - Math.min(...mid) > 3 || r.right > innerWidth - 10 || k.some(b => b.right > r.right + 1)) bad.push(e.textContent.trim().slice(0, 30));
                    }
                    return { n: g.children.length, bad, clipped: [...g.querySelectorAll('.seg .chip')].filter(b => b.scrollWidth > b.clientWidth + 1).map(b => b.textContent) }; }""")
                if os.environ.get('SHOT'): await page.screenshot(path=os.environ['SHOT'].replace('.png', f'-one{w}.png'))
                await page.select_option('#lsBrim', '0')
            check(all(r['n'] >= 10 and not r['bad'] and not r['clipped'] for r in rows.values()),
                  'Menü „Slicen“: jede Zeile einzeilig und vollständig (412 und 360 px Breite)', rows)
            await page.set_viewport_size({'width': 412, 'height': 900})
            # status of the Mac service: green / red / grey
            async def server_state(want):
                await page.click('#btnSettings')
                await page.wait_for_function(f"document.querySelector('#srvRow .macTxt').parentElement.dataset.state === '{want}'", timeout=10000)
                text = await page.inner_text('#srvRow')
                await page.click('#btnSettings'); await page.wait_for_timeout(300)
                return text.split(chr(10))[0]
            await page.click('#bPrint'); await page.wait_for_timeout(300)
            txt_ok = await server_state('ok')
            await page.evaluate("localStorage.setItem('printbridge.slicer', JSON.stringify({url: 'http://127.0.0.1:9', token: 'x'}))")
            await page.reload(); await page.wait_for_timeout(1500)
            await load_model()
            txt_down = await server_state('down')
            del errors[:]                                            # (Chrome refuses port 9: that error belongs to this check)
            await page.evaluate("localStorage.setItem('printbridge.slicer', JSON.stringify({url: '', token: ''}))")
            await page.reload(); await page.wait_for_timeout(1500)
            await load_model()
            txt_none = await server_state('none')
            check('verbunden' in txt_ok and 'nicht erreichbar' in txt_down and 'nicht eingerichtet' in txt_none,
                  'Einstellungen: Orca-Server verbunden, nicht erreichbar, nicht eingerichtet', f'{txt_ok} / {txt_down} / {txt_none}')
            await page.evaluate(f"localStorage.setItem('printbridge.slicer', JSON.stringify({{url: '{service_url}', token: 'apptest', last: {{}}, where: 'local'}}))")
            await page.reload(); await page.wait_for_timeout(1500)
            await load_model()

            # printers: set one up in the app, status, print only after the question about the bed
            await page.click('#btnSettings')
            await page.click('#prAdd')
            await page.wait_for_selector('#sheetPrinter.open')
            await page.select_option('#prModel', 'Prusa CORE One 0.4 nozzle')
            await page.fill('#prName', 'Testdrucker')
            await page.fill('#prHost', f'127.0.0.1:{mock_port}')
            await page.fill('#prPass', 'geheim')
            await page.click('#prTest')
            await page.wait_for_function("document.getElementById('prMsg').textContent.startsWith('Verbunden')", timeout=10000)
            await page.click('#prSave')
            await page.wait_for_function("document.querySelector('#prList .pDot')?.dataset.s === 'idle'", timeout=10000)
            await page.click('#btnSettings'); await page.wait_for_timeout(300)
            await open_print()
            await page.wait_for_function("document.getElementById('lsStat').textContent.includes('bereit')", timeout=15000)
            await slice_here()
            await page.click('#lsSend')
            await page.click('#dlgButtons [data-id="cancel"]')
            await page.wait_for_timeout(500)
            none_sent = not PrusaLink.received
            await page.click('#lsSend')
            await page.click('#dlgButtons [data-id="print"]')
            for _ in range(40):
                if PrusaLink.received:
                    break
                await asyncio.sleep(0.25)
            got = PrusaLink.received[-1] if PrusaLink.received else {}
            PrusaLink.status = {'printer': {'state': 'PRINTING'}, 'job': {'id': 1, 'progress': 42.0, 'time_remaining': 4320}}
            await page.wait_for_function("document.getElementById('lsStat').textContent.includes('42')", timeout=20000)
            pill = await page.inner_text('#prPill')
            await page.click('#lsSend')
            busy_ids = await page.evaluate("[...document.querySelectorAll('#dlgButtons button')].map(b => b.dataset.id).join()")
            await page.click('#dlgButtons [data-id="cancel"]')
            check(none_sent and got.get('print') == '?1' and got.get('bytes', 0) > 10000 and len(PrusaLink.received) == 1
                  and 'Testdrucker · 42 % · noch 1 h 12 min' in pill and busy_ids == 'cancel,send',
                  'Drucker in der App: Status, Drucken nur nach Rückfrage, kein Druckstart während eines Drucks', f'{none_sent} {got} "{pill}" {busy_ids}')
            PrusaLink.status = {'printer': {'state': 'IDLE'}}
            await page.click('#bPrint'); await page.wait_for_timeout(300)

            # version 27: several heads (Snapmaker U1, CORE One INDX), a 3MF with two colours
            sys.path.insert(0, str(REPO / 'server'))
            from test_multicolor import make_3mf
            two = tmp / 'zweifarbig.3mf'
            make_3mf(two, paint='4')
            await page.set_input_files('#fileInput', str(two))
            await page.wait_for_function("document.getElementById('fileName').textContent.includes('zweifarbig')", timeout=30000)
            await page.click('#bPrint')
            await page.wait_for_selector('#lsPrn', state='attached')
            await page.select_option('#lsPrn', 'mac:u1')
            await page.wait_for_selector('[data-lshead="1:3"]:not(:disabled)', timeout=20000)
            on = "[...document.querySelectorAll('#printLocal [data-lshead].on')].filter(b => b.offsetParent).map(b => b.dataset.lshead).join()"
            start = (await page.evaluate(on), await page.input_value('#lsWalls'), await page.is_disabled('[data-lshead="1:4"]'),
                     await page.is_disabled('#lsSlice'), await page.eval_on_selector('[data-lstower=on]', "e => e.classList.contains('on')"),
                     'aus der Datei' in await page.inner_text('#lsFromFile'))
            check(start == ('1:1,2:2,sup:0', '2', True, False, True, True), 'Snapmaker U1: Köpfe vom Drucker, Farben zugeordnet, Werte der Datei, Turm an', start)
            # version 29: sliced on the phone, the same G-code as from the server. First with supports on a head of their own
            def same(a, b):
                """equal but for rounding in the last digit (as in slicer/tests/tolerance.py): (ok, lines, lines, lines that differ)"""
                a, b, num = moves(a), moves(b), re.compile(r'([A-Z])(-?\d*\.?\d+)')
                diff = [(num.findall(x), num.findall(y)) for x, y in zip(a, b) if x != y]
                near = all([k for k, _ in x] == [k for k, _ in y] and all(abs(float(u) - float(v)) < (.000011 if k == 'E' else .0011) for (k, u), (_, v) in zip(x, y)) for x, y in diff)
                return len(a) == len(b) and near and len(diff) <= 12 + len(a) // 20000, len(a), len(b), len(diff)
            await page.click('[data-lshead="sup:1"]')
            res = same(await gcode_of('#lsSlice'), await gcode_of('#lsMac'))
            check(res[0] and res[1] > 5000, 'Snapmaker U1: bemalte 3MF mit Stützen hier gesliced = Server', res)
            await page.click('#lsAgain')
            await page.click('[data-lssup="off"]')
            await page.click('[data-lshead="1:3"]')
            tint = await page.evaluate("(() => { const s = new Set(); window.__stlviewer.scene.traverse(o => { const c = o.isMesh && o.geometry.attributes.color; if (c) s.add([c.getX(0), c.getY(0), c.getZ(0)].map(v => v.toFixed(1)).join('/')); }); return [...s].join(' '); })()")
            g27 = await gcode_of('#lsMac')
            table = await page.evaluate("document.getElementById('lsSum').textContent")
            grams = re.search(r'^; filament used \[mm\] = (.*)', g27, re.M)[1].split(', ')
            used = [i + 1 for i, x in enumerate(grams) if float(x) > 0]
            thumbs = re.findall(r'^; thumbnail(?:_QOI|_PNG)? begin (\d+x\d+)', g27, re.M)
            check(used == [2, 3] and 'Turm' in table and '; wall_loops = 2' in g27 and ';TYPE:Support' not in g27 and thumbs == ['48x48', '300x300'] and '1.0/1.0/1.0' in tint,
                  'Snapmaker U1: 3MF am Server, Farbe 1 auf Kopf 3, Turm, Vorschaubilder, Modell in Farbe der Köpfe', f'{used} "{table}" {thumbs} {tint}')
            here = await gcode_of('#lsSlice')                         # preview and print below use this one
            table2 = await page.evaluate("document.getElementById('lsSum').textContent")
            thumbs2 = re.findall(r'^; thumbnail(?:_QOI|_PNG)? begin (\d+x\d+)', here, re.M)
            check(same(here, g27)[0] and table2 == table and thumbs2 == thumbs, 'Snapmaker U1: 3MF mit Turm hier gesliced = Server, gleiche Angaben', f'{same(here, g27)} "{table2}" {thumbs2}')
            await page.click('#lsPreview')
            await page.wait_for_selector('#gcPrev.show', timeout=20000)
            lay = await page.inner_text('#gcLayer')
            # version 28: the figure shows through, colours of the heads or line types, only the layer or built up to it
            pic = '''() => { const p = document.getElementById('gcPrev').preview, c = document.createElement('canvas'), s = document.getElementById('gcCanvas');
                p.render(); c.width = s.width; c.height = s.height; const g = c.getContext('2d'); g.drawImage(s, 0, 0);
                const d = g.getImageData(0, 0, c.width, c.height).data; let pink = 0, solid = 0, orange = 0, h = 0;
                for (let i = 0; i < d.length; i += 4) { const [R, G, B] = [d[i], d[i+1], d[i+2]]; h = (h * 31 + R + G * 3 + B * 7) % 1000003;
                  if (R - G > 60 && B - G > 20) { pink++; if (G < 45) solid++; } if (R > 200 && G > 100 && G < 160 && B < 60) orange++; }
                return { pink, solid, orange, h } }'''
            await page.evaluate("(() => { const r = document.getElementById('gcRange'); r.value = 140; r.dispatchEvent(new Event('input')); })()")
            views, legends = {}, {}
            for name, colour, build in (('Farbe', 1, 0), ('Farbe Aufbau', 1, 1), ('Linientyp', 0, 0)):
                await page.click(f'[data-gccol="{colour}"]')
                await page.click(f'[data-gcbuild="{build}"]')
                await page.wait_for_timeout(400)
                views[name], legends[name] = await page.evaluate(pic), await page.inner_text('#gcLegend')
            await page.click('#gcLegend button')                      # switch the outer walls off
            await page.wait_for_timeout(300)
            off = await page.evaluate(pic)
            box = await page.locator('#gcCanvas').bounding_box()
            await page.mouse.move(box['x'] + 150, box['y'] + 150); await page.mouse.down()
            await page.mouse.move(box['x'] + 230, box['y'] + 190, steps=4); await page.mouse.up()
            await page.wait_for_timeout(300)
            turned = await page.evaluate(pic)
            check(views['Farbe']['pink'] > 500 and views['Farbe Aufbau']['solid'] > views['Farbe']['solid'] + 200 and views['Linientyp']['pink'] == 0
                  and views['Linientyp']['orange'] > off['orange'] + 50 and turned['h'] != off['h'] and '2 Oben' in legends['Farbe'] and 'Außenwand' in legends['Linientyp'],
                  'Vorschau in 3D: Farben der Köpfe, Linientyp, Aufbau, Ausblenden, Drehen', f'{views} {off} {turned} {legends}')
            await page.click('#gcClose')
            PrusaLink.u1['filament_type'][1] = 'PETG'
            await page.click('#lsSend')
            await page.wait_for_selector('#dialog.show .hcRow')
            wrong = (await page.evaluate("[...document.querySelectorAll('#dlgButtons button')].map(b => b.dataset.id).join()"), 'jetzt PETG' in await page.inner_text('#dlgText'))
            await page.click('#dlgButtons [data-id="close"]')
            PrusaLink.u1['filament_type'][1] = 'PLA'
            await page.click('#lsSend')
            await page.wait_for_selector('#dialog.show .hcRow')
            before = len(PrusaLink.uploads)
            await page.click('#dlgButtons [data-id="print"]')
            for _ in range(80):
                if len(PrusaLink.uploads) > before: break
                await asyncio.sleep(0.25)
            check(wrong == ('close', True) and before == 0 and len(PrusaLink.uploads) == 1 and PrusaLink.uploads[0]['print'] and '/ 150' in lay,
                  'Snapmaker U1: Vorschau, falsches Material sperrt den Druck, sonst Druck nach Rückfrage', f'{wrong} {PrusaLink.uploads} {lay}')
            await page.click('#lsAgain')
            await page.click('[data-lstower="off"]')
            g27 = await gcode_of('#lsMac')
            check(';TYPE:Prime tower' not in g27, 'Reinigungsturm aus')
            # version 30: purge volume, support head for the interface only, 0 mm distance. Head 3 gets PETG, the model lies tilted
            await page.click('#lsAgain')
            await page.click('#lsLoad')
            await page.click('#bOrient'); await page.click('[data-rstep="22.5"]'); await page.click('[data-rot="x"][data-dir="1"]')
            await page.wait_for_timeout(300)
            PrusaLink.u1['filament_type'][2] = 'PETG'
            await page.click('#bPrint')
            await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            await page.wait_for_function("document.querySelector('[data-lshead=\"sup:3\"]')?.textContent.includes('PETG')", timeout=20000)
            seen = lambda sel: page.is_visible(sel)
            rows = lambda: page.evaluate("""() => [...document.querySelectorAll('#printLocal [data-lshead^="sup:"].on, #printLocal [data-lspart].on, #printLocal [data-lsgap0].on')]
                .filter(b => b.offsetParent).map(b => b.dataset.lshead || b.dataset.lspart || 'gap' + b.dataset.lsgap0).join()""")
            await page.click('[data-lssup="off"]'); v31 = [await rows()]
            await page.click('[data-lssup="everywhere"]'); v31 += [await rows()]                      # Auto, no more rows
            await page.click('[data-lshead="1:1"]'); await page.click('[data-lshead="2:2"]')
            await page.click('[data-lshead="sup:2"]'); v31 += [await rows()]                          # the material of the model: whole supports
            await page.click('[data-lshead="sup:3"]'); v31 += [await rows()]                          # PETG: the interface, with the distance of the profile
            await page.click('[data-lsgap0="1"]'); await page.click('[data-lspart="all"]'); v31 += [await rows()]
            await page.click('[data-lshead="sup:0"]'); await page.click('[data-lshead="sup:3"]'); v31 += [await rows()]      # 0 mm does not come back by itself
            await page.click('[data-lspart="interface"]')
            await page.click('[data-lshead="2:3"]'); v31 += [await rows(), 'mehrere Materialien' in await page.inner_text('#lsSupHint')]      # model of PLA and PETG: no 0 mm
            await page.click('[data-lshead="2:2"]'); v31 += ['mehrere Materialien' in await page.inner_text('#lsSupHint')]
            await page.click('[data-lstower="off"]'); vols = [await seen('#lsVol')]
            await page.click('[data-lstower="on"]')
            vols += await page.evaluate("[...document.getElementById('lsVol').options].map(o => o.textContent.trim())")
            check(v31 == ['', 'sup:0', 'sup:2', 'sup:3,interface,gap0', 'sup:3,all,gap1', 'sup:3,all,gap0', 'sup:3,interface', True, False] and vols == [False, 'Spülen 15 mm³', 'Spülen 30 mm³', 'Spülen 45 mm³', 'Spülen 60 mm³', 'Spülen 80 mm³'],
                  'Menü der Stützen: Auto, Trennschicht oder ganze Stütze nur bei anderem Material, 0 mm nie von selbst; Spülvolumen', f'{v31} {vols}')
            KEYS = ('support_filament', 'support_interface_filament', 'support_top_z_distance', 'support_interface_spacing', 'support_interface_pattern', 'prime_volume')
            values = lambda g: [re.search(rf'^; {k} = (.*)$', g, re.M)[1] for k in KEYS]
            for text, clicks, volume, want in (('Nur Trennschicht', [], '30', ['0', '3', '0.2', '0.5', 'auto', '30']),
                                               ('Nur Trennschicht mit 0 mm', ['[data-lsgap0="1"]'], '80', ['0', '3', '0', '0', 'rectilinear_interlaced', '80']),
                                               ('Ganze Stütze PETG mit 0 mm', ['[data-lspart="all"]'], '45', ['3', '3', '0', '0', 'rectilinear_interlaced', '45']),
                                               ('Stütz-Kopf Auto', ['[data-lshead="sup:0"]'], '45', ['0', '0', '0.2', '0.5', 'auto', '45'])):
                for c in clicks: await page.click(c)
                await page.select_option('#lsVol', volume)
                a, b = await gcode_of('#lsSlice'), await gcode_of('#lsMac')
                res = same(a, b)
                check(res[0] and values(a) == values(b) == want, f'Snapmaker U1: {text}, Spülvolumen {volume}, hier gesliced = Server', f'{res} {values(a)} {values(b)}')
                await page.click('#lsAgain')
            await page.click('[data-lshead="sup:3"]'); await page.click('#lsStruct')
            cut = {}
            for w in (412, 360):                                         # the fullest menu: nothing cut off
                await page.set_viewport_size({'width': w, 'height': 900}); await page.wait_for_timeout(300)
                cut[w] = await page.evaluate('''() => { const c = document.createElement('canvas').getContext('2d'), out = [];
                    for (const b of document.querySelectorAll('#printLocal .chip')) if (b.offsetParent && b.scrollWidth > b.clientWidth + 1) out.push(b.textContent);
                    for (const s of document.querySelectorAll('#lsVol, #lsWalls, #lsTop, #lsBottom, #lsInfill, #lsBrim')) { const y = getComputedStyle(s); c.font = y.font;
                      if (s.offsetParent && c.measureText(s.selectedOptions[0].textContent).width > s.clientWidth - parseFloat(y.paddingLeft) - parseFloat(y.paddingRight) + 1) out.push(s.id); }
                    return out; }''')
            await page.set_viewport_size({'width': 412, 'height': 900})
            check(cut == {412: [], 360: []}, 'Menü mit zwei Farben, Stützen aus PETG und offener Struktur: nichts abgeschnitten (412 und 360 px)', cut)
            await page.click('#lsStruct')
            if os.environ.get('SHOT'):
                await page.click('[data-lshead="sup:3"]')
                for w in (412, 360):
                    await page.set_viewport_size({'width': w, 'height': 900}); await page.wait_for_timeout(300)
                    await page.screenshot(path=os.environ['SHOT'].replace('.png', f'-{w}.png'))
                await page.set_viewport_size({'width': 412, 'height': 900})
                await page.click('#lsInfo'); await page.wait_for_timeout(300)
                await page.screenshot(path=os.environ['SHOT'].replace('.png', '-info.png')); await page.click('#dlgButtons [data-id="close"]')
                await page.click('#lsStruct'); await page.wait_for_timeout(200)
                await page.screenshot(path=os.environ['SHOT']); await page.click('#lsStruct')
            await page.click('#lsLoad')
            reset = (await page.input_value('#lsVol'), await seen('[data-lshead="sup:0"].on'), await page.is_disabled('#lsLoad'))
            check(reset == ('45', True, True), 'Profilwerte setzt auch die neuen Werte zurück', reset)
            PrusaLink.u1['filament_type'][2] = 'PLA'
            await page.click('#bOrient'); await page.click('[data-rot="x"][data-dir="-1"]')
            await page.click('#bPrint')
            await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            await page.wait_for_function("document.querySelector('[data-lshead=\"sup:3\"]')?.textContent.includes('PLA')", timeout=20000)
            # two parts: the layout of the file is kept, or arranged anew if one stands where the prime tower goes
            for x, y, text in ((100, 100, 'Anordnung der Datei'), (30, 225, 'neu angeordnet')):
                pair = tmp / f'paar{x}.3mf'
                make_3mf(pair, items=((60, 60), (x, y)))
                await page.set_input_files('#fileInput', str(pair))
                await page.wait_for_timeout(500)
                if await page.is_visible('#dialog.show [data-id="discard"]'): await page.click('#dialog.show [data-id="discard"]')     # was turned above
                await page.wait_for_function(f"document.getElementById('fileName').textContent.includes('paar{x}')", timeout=30000)
                if not await page.evaluate("document.getElementById('sheetPrint').classList.contains('open')"): await page.click('#bPrint')
                await page.wait_for_timeout(600)
                await page.wait_for_selector('[data-lshead="1:3"]:not(:disabled)', timeout=20000)
                a = await gcode_of('#lsSlice')
                new = 'neu angeordnet' in await page.inner_text('#toast')
                res = same(a, await gcode_of('#lsMac'))
                check(res[0] and new == (x == 30), f'Snapmaker U1: zwei Teile hier gesliced = Server, {text}', f'{res} {new}')
                await page.click('#lsAgain')
            for n in (4, 8):
                await page.select_option('#lsPrn', f'mac:Prusa CORE One INDX {n}T HF 0.4 nozzle')
                await page.click('#lsHeadsLink')
                await page.wait_for_selector('#sheetHeads.open')
                for i, c in ((0, '#101010'), (n - 1, '#c62828')):
                    await page.evaluate("([i, c]) => { const e = document.querySelector(`[data-hdcol=\"${i}\"]`); e.value = c; e.dispatchEvent(new Event('input')); }", [i, c])
                await page.click('#hdSave')
                await page.wait_for_selector(f'[data-lshead="2:{n}"].on')
                if n == 8:                                      # Auto and eight heads in one line on a phone
                    await page.wait_for_timeout(400); await page.click('[data-lssup="everywhere"]')
                    wide = await page.evaluate("[...document.querySelectorAll('[data-lshead^=\"sup:\"]')].map(b => b.scrollWidth > b.clientWidth ? b.textContent : '').join('')")
                    fits = await page.evaluate("(() => { const r = [...document.querySelectorAll('[data-lshead^=\"sup:\"]')].map(b => b.getBoundingClientRect()); return r.length === 9 && r.every(x => x.top === r[0].top && x.right <= innerWidth); })()")
                    check(fits and not wide, 'CORE One INDX 8T: Auto und acht Köpfe passen in eine Zeile', f'{fits} {wide}')
                    if os.environ.get('SHOT'):
                        await page.evaluate("document.querySelector('[data-lssup]').scrollIntoView({ block: 'center' })"); await page.screenshot(path=os.environ['SHOT'].replace('.png', '-indx.png'))
                await page.click('[data-lssup="off"]')
                g27 = await gcode_of('#lsMac')
                grams = re.search(r'^; filament used \[mm\] = (.*)', g27, re.M)[1].split(', ')
                check([i + 1 for i, x in enumerate(grams) if float(x) > 0] == [1, n] and ';TYPE:Prime tower' not in g27
                      and f'; printer_settings_id = Prusa CORE One INDX {n}T HF 0.4 nozzle' in g27, f'CORE One INDX {n}T: Köpfe eingetragen, Köpfe 1 und {n}, ohne Turm', grams)
                res = same(await gcode_of('#lsSlice'), g27)
                check(res[0], f'CORE One INDX {n}T: hier gesliced = Server', res)
                await page.click('#lsAgain')
                await page.click('#lsLoad')                    # changed values would ask when switching the printer
            await page.click('#bPrint'); await page.wait_for_timeout(300)
            await load_model()                               # an STL on one head
            await page.click('#bPrint')
            await page.wait_for_selector('[data-lshead="0:8"]:not(:disabled)')
            await page.click('[data-lshead="0:8"]')
            res = same(await gcode_of('#lsSlice'), await gcode_of('#lsMac'))
            check(res[0], 'CORE One INDX 8T: STL auf Kopf 8 hier gesliced = Server', res)
            await page.click('#lsAgain')
            await page.select_option('#lsPrn', 'coreone')
            # version 30: a big figure is drawn with fewer lines while it moves, completely again shortly after
            await page.click('#bPrint'); await page.wait_for_timeout(300)
            await page.set_input_files('#fileInput', str(TESTS / 'parts' / 'bunny.stl'))
            await page.wait_for_function("document.getElementById('fileName').textContent.includes('bunny')", timeout=30000)
            await open_print()
            await page.click('#lsSlice'); await page.wait_for_selector('#lsResult', state='visible', timeout=240000)
            await page.click('#lsPreview'); await page.wait_for_selector('#gcPrev.show', timeout=30000); await page.wait_for_timeout(500)
            lines = "(() => { const p = document.getElementById('gcPrev').preview; return [p.gl.ghost.geometry.instanceCount, p.gl.full]; })()"
            box = await page.locator('#gcCanvas').bounding_box()
            n0, h0 = await page.evaluate(lines), await page.evaluate(pic)
            await page.mouse.move(box['x'] + 200, box['y'] + 200); await page.mouse.down(); await page.mouse.move(box['x'] + 260, box['y'] + 230, steps=4)
            await page.wait_for_timeout(100)
            n1 = await page.evaluate(lines)
            if os.environ.get('SHOT'): await page.screenshot(path=os.environ['SHOT'].replace('.png', '-move.png'))
            await page.mouse.up(); await page.wait_for_timeout(400)
            n2 = await page.evaluate(lines)
            if os.environ.get('SHOT'): await page.screenshot(path=os.environ['SHOT'].replace('.png', '-rest.png'))
            await page.mouse.wheel(0, 100); n3 = await page.evaluate(lines); await page.wait_for_timeout(400); n4 = await page.evaluate(lines)
            check(n0[1] and n2 == n0 == n4 and not n1[1] and not n3[1] and n1[0] <= 80000 < n0[0], 'Vorschau: beim Drehen und Zoomen weniger Linien, danach wieder alle', f'{n0} {n1} {n2} {n3} {n4}')
            await page.click('#gcClose')
            await page.click('#bPrint'); await page.wait_for_timeout(300)
            await load_model()

            # coordinate system in the viewer: X, Y, Z at the bed's origin, size follows the bed
            def axes_js(): return """() => { const v = window.__stlviewer, out = {};
                v.scene.traverse(o => { if (o.userData.axis) { out[o.userData.axis] = out[o.userData.axis] || {}; out[o.userData.axis][o.isSprite ? 'label' : 'bar'] = o.position.toArray().map(x => Math.round(x)); } });
                let bed = null; v.scene.traverse(o => { if (o.isLineSegments && o.geometry.type === 'EdgesGeometry') { o.geometry.computeBoundingBox(); const b = o.geometry.boundingBox; bed = [Math.round(b.max.x - b.min.x), Math.round(b.max.y - b.min.y)]; } });
                return { out, bed } }"""
            ax = await page.evaluate(axes_js())
            ok_axes = all(k in ax['out'] and 'bar' in ax['out'][k] and 'label' in ax['out'][k] for k in 'XYZ')

            check(ok_axes and ax['bed'] == [250, 220], 'Koordinatensystem X, Y, Z am Bettursprung in der Ansicht (CORE One, Bett 250 × 220)', ax)
            await open_print()
            await page.select_option('#lsPrn', 'coreonel_hf')
            await page.wait_for_timeout(500)
            ax2 = await page.evaluate(axes_js())
            len_l = ax2['out']['X']['label'][0]
            check(ax2['bed'] == [300, 300] and all(k in ax2['out'] for k in 'XYZ') and len_l > ax['out']['X']['label'][0],
                  'Koordinatensystem nach dem Druckerwechsel mit der Bettgröße des CORE One L (300 × 300)', ax2)
            await page.select_option('#lsPrn', 'coreone')
            # G-code preview: bed outline and axes (red, green, blue pixels near the origin)
            table = await slice_here()
            await page.click('#lsPreview')
            await page.wait_for_selector('#gcPrev.show', timeout=30000)
            await page.wait_for_timeout(300)
            px = await page.evaluate("""() => { const p = document.getElementById('gcPrev').preview, G = p.gl, c = document.createElement('canvas'), src = document.getElementById('gcCanvas');
                G.controls.target.set(125, 110, 0); G.camera.position.set(125, -420, 480); G.camera.near = 1; G.camera.far = 5000; G.camera.updateProjectionMatrix(); G.controls.update();
                p.render(); c.width = src.width; c.height = src.height; const g = c.getContext('2d'); g.drawImage(src, 0, 0);
                const d = g.getImageData(0, 0, c.width, c.height).data, n = {r: 0, g: 0, b: 0};
                for (let i = 0; i < d.length; i += 4) { const R = d[i], G = d[i+1], B = d[i+2], A = d[i+3]; if (A < 200) continue;
                  if (Math.abs(R-229)<12 && Math.abs(G-57)<12 && Math.abs(B-53)<12) n.r++;
                  if (Math.abs(R-67)<12 && Math.abs(G-160)<12 && Math.abs(B-71)<12) n.g++;
                  if (Math.abs(R-30)<12 && Math.abs(G-136)<12 && Math.abs(B-229)<12) n.b++; }
                return n }""")
            check(px['r'] > 20 and px['g'] > 20 and px['b'] > 5, 'Vorschau: Achsen X, Y, Z am Bettursprung sichtbar', px)
            await page.click('#gcClose')
            # alignment: grey ghost of the state before the change, until the next change
            await page.click('#bOrient')
            ghost0 = await page.evaluate('window.__stlviewer.ghost === null')
            await page.click('[data-rstep="45"]')
            await page.click('[data-rot="z"][data-dir="1"]')
            g1 = await page.evaluate('window.__stlviewer.ghost ? window.__stlviewer.ghost.children.length : 0')
            await page.wait_for_timeout(1500)
            g2 = await page.evaluate('window.__stlviewer.ghost ? window.__stlviewer.ghost.children.length : 0')
            await page.click('[data-rot="x"][data-dir="1"]')
            m_now = await page.evaluate('window.__stlviewer.ghost.children[0].matrix.toArray().map(x => +x.toFixed(2)).join()')
            await page.click('[data-rot="x"][data-dir="-1"]')       # back to flat: the orientation is remembered per file
            await page.click('[data-rot="z"][data-dir="-1"]')
            await page.click('#bOrient')
            await page.evaluate('document.getElementById("splash")?.classList.add("hide")')
            await page.set_input_files('#fileInput', str(MODEL))
            await page.wait_for_selector('#dialog.show', timeout=5000)
            await page.click('#dlgButtons [data-id="discard"]')
            await page.wait_for_timeout(800)
            g3 = await page.evaluate('window.__stlviewer.ghost === null')
            check(ghost0 and g1 == 1 and g2 == 1 and g3, 'Ausrichten: graues Abbild des alten Stands bleibt bis zur nächsten Änderung, neues Modell löscht es',
                  f'vorher keins {ghost0}, nach Drehen {g1}, später {g2}, nach neuem Modell weg {g3}')
            # settings of the Print Bridge: orange as the default colour
            await page.click('#btnSettings')
            orange = await page.evaluate("document.getElementById('colorOrange') ? document.getElementById('colorPick').value : null")
            await page.evaluate("document.getElementById('colorPick').value = '#2255cc'; document.getElementById('colorPick').dispatchEvent(new Event('input'))")
            await page.click('#colorOrange')
            after_orange = (await page.input_value('#colorPick'), await page.evaluate("JSON.parse(localStorage.getItem('printbridge.settings')).color"))
            check(orange == '#ff8a1f' and after_orange == ('#ff8a1f', '#ff8a1f'), 'Einstellungen: Standardfarbe Orange ist da und voreingestellt', f'{orange} {after_orange}')
            await page.click('#btnSettings')
            await open_print()

            # 6b. memory warning: a device that reports 0.25 GB is asked before slicing; "Abbrechen" stops without a result
            await page.evaluate("Object.defineProperty(navigator, 'deviceMemory', { value: 0.25, configurable: true })")
            await page.click('#lsSlice')
            await page.wait_for_selector('#dialog.show', timeout=20000)
            mem_ids = await page.evaluate("[...document.querySelectorAll('#dlgButtons button')].map(b => b.dataset.id).join()")
            await page.click('#dlgButtons [data-id="cancel"]')
            await page.wait_for_timeout(800)
            shown = await page.is_visible('#lsResult')
            check(mem_ids == 'cancel,go' and not shown, 'Speicherwarnung vor dem Slicen: Frage mit Abbrechen und Trotzdem slicen, Abbrechen slict nicht',
                  f'{mem_ids}, Ergebnis sichtbar {shown}')

            # version 32: copies ("Anzahl"), the same G-code on the phone and on the server
            def same32(a, b):
                a, b, num = moves(a), moves(b), re.compile(r'([A-Z])(-?\d*\.?\d+)')
                diff = [(num.findall(x), num.findall(y)) for x, y in zip(a, b) if x != y]
                near = all([k for k, _ in x] == [k for k, _ in y] and all(abs(float(u) - float(v)) < (.000011 if k == 'E' else .0011) for (k, u), (_, v) in zip(x, y)) for x, y in diff)
                return len(a) == len(b) and near and len(diff) <= 12 + len(a) // 20000, len(a), len(b), len(diff)
            objects = lambda g: len(set(re.findall(r'^; printing object (.+)$', g, re.M)))
            minutes = lambda g: re.search(r'(?:total estimated time|estimated printing time \(normal mode\))\s*[:=] ([^;\n]+)', g)[1]
            badge = lambda: page.evaluate("(document.getElementById('lsCount')?.offsetParent && document.getElementById('lsCount').textContent) || ''")
            async def count(v):
                await page.fill('#lsN', str(v)); await page.press('#lsN', 'Tab'); await page.wait_for_timeout(200)
                return await page.input_value('#lsN')
            async def open_model(path, stem):
                await page.set_input_files('#fileInput', str(path))
                await page.wait_for_timeout(500)
                if await page.is_visible('#dialog.show [data-id="discard"]'): await page.click('#dialog.show [data-id="discard"]')
                await page.wait_for_function(f"document.getElementById('fileName').textContent.includes('{stem}')", timeout=30000)
                if not await page.evaluate("document.getElementById('sheetPrint').classList.contains('open')"): await page.click('#bPrint')
                await page.wait_for_selector('#lsN', timeout=20000); await page.wait_for_timeout(600)
            await page.reload(); await page.wait_for_timeout(1500)      # 6b pretended to have little memory
            await load_model(); await open_print()
            await page.select_option('#lsPrn', 'coreone'); await page.wait_for_timeout(500)
            start = (await page.input_value('#lsN'), await badge(), await page.is_disabled('[data-lsn="-1"]'))
            one = await gcode_of('#lsSlice')
            await page.click('#lsAgain')
            typed = [await count(150), await count(0), await count(7), await count('x')]
            check(start == ('1', '', True) and typed == ['99', '1', '7', '7'], 'Anzahl: Vorgabe 1, Grenzen 1 und 99, Eintippen', f'{start} {typed}')
            await page.click('[data-lsn="-1"]')
            orange = await page.evaluate("document.getElementById('lsN').classList.contains('on')")
            check(await page.input_value('#lsN') == '6' and await badge() == '× 6' and orange and not await page.is_disabled('#lsLoad'),
                  'Anzahl 6: orange, „× 6“ beim Dateinamen, Profilwerte aktiv')
            a = await gcode_of('#lsSlice'); table = await page.evaluate("document.getElementById('lsSum').textContent")
            b = await gcode_of('#lsMac')
            res = same32(a, b)
            check(res[0] and objects(a) == objects(b) == 6 and minutes(a) != minutes(one), 'CORE One, 6 Kopien: hier gesliced = Server', f'{res} {objects(a)} {objects(b)} "{table}"')
            await page.click('#lsAgain')
            await page.click('#lsLoad')
            check(await page.input_value('#lsN') == '1' and await badge() == '', 'Profilwerte setzt die Anzahl auf 1')
            back = await gcode_of('#lsSlice')
            check(moves(back) == moves(one), 'Anzahl wieder 1: G-Code wie zuvor')
            await page.click('#lsAgain')
            await page.select_option('#lsPrn', 'miniis'); await page.wait_for_timeout(500)
            await count(99)
            msgs = []
            for button in ('#lsSlice', '#lsMac'):
                await page.evaluate("document.getElementById('toast').textContent = ''")
                await page.click(button)
                await page.wait_for_function("document.getElementById('toast').textContent.includes('Slicen fehlgeschlagen')", timeout=240000)
                msgs.append(await page.inner_text('#toast'))
                await page.wait_for_timeout(800)
            check(all('passen nicht auf eine Platte' in m for m in msgs), '99 Würfel auf der MINI: Meldung, hier und am Server', msgs)
            errors[:] = [e for e in errors if 'status of 422' not in e]      # the refusal above, as expected
            await open_model(two, 'zweifarbig')
            check(await page.input_value('#lsN') == '1' and await badge() == '', 'neues Modell setzt die Anzahl auf 1')
            await page.select_option('#lsPrn', 'mac:u1')
            await page.wait_for_selector('[data-lshead="1:3"]:not(:disabled)', timeout=20000)
            await count(4)
            a, b = await gcode_of('#lsSlice'), await gcode_of('#lsMac')
            res = same32(a, b)
            check(res[0] and objects(a) == objects(b) == 4, 'Snapmaker U1, 3MF mit zwei Farben, 4 Kopien: hier gesliced = Server', f'{res} {objects(a)} {objects(b)}')
            await page.click('#lsAgain')
            cut = {}
            for w in (412, 360):
                await page.set_viewport_size({'width': w, 'height': 900}); await page.wait_for_timeout(300)
                cut[w] = await page.evaluate("[...document.querySelectorAll('#printLocal .chip, #lsN, #lsCount')].filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 1).map(e => e.id || e.textContent)"
                                             ".concat([...document.querySelectorAll('#lsN, #lsCount, [data-lsn]')].filter(e => e.getBoundingClientRect().right > innerWidth).map(e => e.id || e.textContent))")
                if os.environ.get('SHOT'): await page.screenshot(path=os.environ['SHOT'].replace('.png', f'-count{w}.png'))
            await page.set_viewport_size({'width': 412, 'height': 900})
            check(cut == {412: [], 360: []}, 'Menü mit Anzahl 4: nichts abgeschnitten (412 und 360 px)', cut)
            await open_model(MODEL, MODEL.stem)
            await page.select_option('#lsPrn', 'coreone'); await page.wait_for_timeout(500)
            if os.environ.get('SHOT'):
                await count(4); await gcode_of('#lsSlice')
                await page.screenshot(path=os.environ['SHOT'].replace('.png', '-result.png'))
                await page.evaluate("localStorage.setItem('stlviewer.lang', 'en'); localStorage.setItem('printbridge.lang', 'en')")
                await page.reload(); await page.wait_for_timeout(1500)
                await load_model(); await open_print(); await count(4)
                await page.screenshot(path=os.environ['SHOT'].replace('.png', '-en.png'))
                await page.evaluate("localStorage.removeItem('stlviewer.lang'); localStorage.removeItem('printbridge.lang')")
                await page.reload(); await page.wait_for_timeout(1500)
            await load_model()
            await open_print()

            # version 33: simplify flat areas (a finely divided box), undo
            def grid_stl(path, n=40, s=20.0, noise=0.0):
                v = [(0,0,0),(s,0,0),(s,s,0),(0,s,0),(0,0,s),(s,0,s),(s,s,s),(0,s,s)]
                tris = []
                for f in [(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]:
                    a, b, c, d = (v[i] for i in f)
                    at = lambda i, j: tuple(a[k] + (b[k]-a[k])*i/n + (d[k]-a[k])*j/n for k in range(3))
                    for i in range(n):
                        for j in range(n):
                            tris += [(at(i,j), at(i+1,j), at(i+1,j+1)), (at(i,j), at(i+1,j+1), at(i,j+1))]
                if noise:      # roughen every corner a little, the same way in every triangle
                    bump = lambda p: tuple(c + noise * ((hash((tuple(round(x, 3) for x in p), k)) % 1000) / 1000 - 0.5) for k, c in enumerate(p))
                    tris = [tuple(bump(p) for p in t) for t in tris]
                out = bytearray(80) + struct.pack('<I', len(tris))
                for t in tris:
                    out += struct.pack('<12fH', 0, 0, 0, *t[0], *t[1], *t[2], 0)
                path.write_bytes(out)
            grid = tmp / 'grid.stl'
            grid_stl(grid)
            await page.set_input_files('#fileInput', str(grid))
            await page.wait_for_timeout(500)
            if await page.evaluate("!!document.querySelector('#dlgButtons [data-id=\\'discard\\']')?.offsetParent"):
                await page.click('#dlgButtons [data-id="discard"]')
            await page.wait_for_function("document.querySelector('#fileName').textContent.includes('grid')")
            await page.wait_for_timeout(1500)
            await page.evaluate("document.querySelector('#btnSimplify').click()")
            await page.wait_for_function("document.querySelector('#btnUnsimplify').style.display === ''", timeout=60000)
            text = await page.evaluate("document.querySelector('#toast').textContent")
            check(re.sub(r'\D', '', text) == '1920012', 'Flächen vereinfachen: 19 200 Dreiecke werden 12', text)
            await page.evaluate("document.querySelector('#btnUnsimplify').click()")
            await page.wait_for_timeout(500)
            await page.evaluate("document.querySelector('#btnSimplify').click()")
            await page.wait_for_function("document.querySelector('#toast').textContent.includes('12')", timeout=60000)
            text = await page.evaluate("document.querySelector('#toast').textContent")
            check(re.sub(r'\D', '', text) == '1920012', 'Rückgängig stellt die Dreiecke wieder her', text)
            def tris(text): return int(re.sub(r'\D', '', text.split('→')[1]))
            grid_stl(grid, noise=0.004)
            await page.set_input_files('#fileInput', str(grid))
            await page.wait_for_timeout(500)
            if await page.evaluate("!!document.querySelector('#dlgButtons [data-id=\\'discard\\']')?.offsetParent"):
                await page.click('#dlgButtons [data-id="discard"]')
            await page.wait_for_timeout(1500)
            counts = []
            for step in (0, 3, 0):
                await page.evaluate(f"(() => {{ const r = document.querySelector('#simplifyRange'); r.value = {step}; r.oninput({{ target: r }}); document.querySelector('#toast').textContent = ''; document.querySelector('#btnSimplify').click(); }})()")
                await page.wait_for_function("document.querySelector('#toast').textContent !== ''", timeout=60000)
                text = await page.evaluate("document.querySelector('#toast').textContent")
                counts.append(tris(text) if '→' in text else 19200)
            check(counts[1] < counts[0] / 5 and counts[2] == counts[0], 'Regler: größere Abweichung vereinfacht stärker, zurück wie vorher', counts)
            if os.environ.get('SHOT'):
                await page.evaluate("document.querySelector('#bannerClose').click(); document.querySelector('#bCheck')?.click()")
                await page.wait_for_timeout(300)
                if not await page.is_visible('#btnSimplify'):
                    await page.evaluate("document.querySelector('#sheetCheck').classList.add('open')")
                await page.wait_for_timeout(500)
                await page.screenshot(path=os.environ['SHOT'].replace('.png', '-flaechen.png'))
                await page.evaluate("document.querySelector('#sheetCheck').classList.remove('open')")

            # 7. offline: web server stopped, the app comes from the service worker
            web.shutdown()
            web.server_close()
            await page.reload()
            await page.wait_for_timeout(1500)
            await load_model()
            await open_print()
            t0 = time.time()
            table = await slice_here()
            check('Schichten' in table, f'Offline gesliced in {time.time() - t0:.1f} s')

            check(not errors, 'Keine Fehler in der Konsole', errors[:3])
            await browser.close()
    finally:
        service.terminate()
        mock.shutdown()
    print('Alles in Ordnung.' if not failures else f'{failures} Fehler.')
    sys.exit(failures)


asyncio.run(main())
