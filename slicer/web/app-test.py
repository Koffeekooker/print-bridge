#!/usr/bin/env python3
"""App test of the Print Bridge with the Mini-Slicer: run after every publish-print-bridge.sh,
before committing. Uses Google Chrome without a window and the real app files of this repository.

  - the app is served like GitHub Pages: plain files, no COOP/COEP headers
  - the Print Bridge service (server/slicer_server.py) runs with a test configuration,
    the CORE One is a stand-in for PrusaLink that only stores what it receives
  - nothing leaves the Mac; everything runs on 127.0.0.1 and is stopped at the end

What is checked (each line OK / FEHLER, exit code = number of failures):
  service worker + cross-origin isolation, loading a model through the file dialog, the sheet
  "Slicen" with "Hier slicen" and "Am Mac slicen", slicing on the phone (same moves as OrcaSlicer,
  thumbnails, no request to the outside), preview, sending + printing via the Mac, the same
  settings sliced on the Mac (same moves), a printer only the Mac knows, slicing offline.

usage: slicer/web/app-test.sh [MODEL.stl]   (the .sh sets up the Python environment once)
"""
import asyncio, http.server, json, os, re, socket, subprocess, sys, tempfile, threading, time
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
id = "mini"
name = "Prusa MINI"
machine = "Prusa MINI 0.4 nozzle"
upload = "none"
''')
    proc = subprocess.Popen([sys.executable, str(REPO / 'server' / 'slicer_server.py'), '--config', str(cfg)],
                            stdout=open(tmp / 'service.log', 'w'), stderr=subprocess.STDOUT)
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
                await page.wait_for_selector('#lsSlice', state='visible', timeout=20000)

            async def slice_here():
                await page.click('#lsSlice')
                await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
                return await page.inner_text('#lsResTable')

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
            build = re.search(r"const VERSION = PREFIX \+ '-(v\d+)-([0-9a-f]{8})'", (REPO / 'sw.js').read_text())
            splash = await page.inner_text('#splashVer')
            check(build is not None and splash.endswith(f'{build[1]} · {build[2]}'), 'Version auf dem Startbildschirm', splash)

            # 2. viewer + print sheet
            await load_model()
            check(True, 'Modell über den Dateidialog geladen')
            await open_print()
            await page.wait_for_timeout(1000)                # printers of the Mac arrive in the background
            both = [await page.inner_text(b) for b in ('#lsSlice', '#lsMac')]
            usable = [not await page.is_disabled(b) for b in ('#lsSlice', '#lsMac')]
            check(both == ['Hier slicen', 'Am Mac slicen'] and all(usable) and not await page.query_selector('[data-where]'),
                  'Ein Menü „Slicen“ mit „Hier slicen“ und „Am Mac slicen“', f'{both} {usable}')

            # 3. slicing on the phone
            n0 = len(requests)
            t0 = time.time()
            table = await slice_here()
            check('Schichten' in table, f'Hier gesliced in {time.time() - t0:.1f} s', table.replace('\n', ' | '))
            outside = [u for u in requests[n0:] if not u.startswith(origin)]
            check(not outside, 'Keine Anfrage nach außen beim Slicen', outside[:3])
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gfile = tmp / (await d.value).suggested_filename
            await (await d.value).save_as(gfile)
            gcode = gfile.read_text()
            thumbs = re.findall(r'; thumbnail\w* begin (\d+x\d+)', gcode)
            check(len(thumbs) == 5, 'Vorschaubilder fürs Display', thumbs)
            ref = sorted(REFERENCE.glob('*.gcode'))
            if MODEL.name == 'cube20.stl' and ref:
                a, b = moves(ref[0].read_text()), moves(gcode)
                diff = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None)
                check(len(a) == len(b) and diff is None, 'Gleiche Bewegungen wie OrcaSlicer 2.5.3',
                      f'{len(a)}/{len(b)} Zeilen' + (f', erste Abweichung Zeile {diff}' if diff is not None else ''))

            # 4. preview
            await page.click('#lsPreview')
            await page.wait_for_selector('#gcPrev.show', timeout=30000)
            check(True, 'Vorschau', await page.inner_text('#gcLayer'))
            await page.click('#gcClose')

            # 5. send and print via the Mac
            await page.click('#lsSend')
            await page.wait_for_function("document.getElementById('toast').classList.contains('show') && "
                                         "!document.getElementById('busy').classList.contains('show')", timeout=60000)
            check(len(PrusaLink.received) == 1 and PrusaLink.received[0]['print'] == '?0',
                  'An Drucker senden', await page.inner_text('#toast'))
            await page.click('#lsSendPrint')
            await page.click('#lsSendPrint')
            await page.wait_for_function("document.getElementById('toast').textContent.includes('gestartet')", timeout=60000)
            check(len(PrusaLink.received) == 2 and PrusaLink.received[1]['print'] == '?1',
                  'Senden und drucken (zweimal tippen)', await page.inner_text('#toast'))

            # 6. the same settings on the Mac: changed shells, infill, brim -> same moves as here
            await page.select_option('#lsTop', '2')
            await page.select_option('#lsBottom', '6')
            await page.select_option('#lsInfill', '20')
            await page.click('[data-lsbrim="3"]')
            shell_hint = await page.inner_text('#lsShellHint')
            here = await slice_here()
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            g_here = tmp / ('here-' + (await d.value).suggested_filename)
            await (await d.value).save_as(g_here)
            await page.click('#lsMac')
            await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
            on_mac = await page.inner_text('#lsResTable')
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            g_mac = tmp / ('mac-' + (await d.value).suggested_filename)
            await (await d.value).save_as(g_mac)
            th, tm = g_here.read_text(), g_mac.read_text()
            same = moves(th) == moves(tm)
            keys = all(f'; {k} = {v}' in t for t in (th, tm) for k, v in
                       (('top_shell_layers', 2), ('top_shell_thickness', 0), ('bottom_shell_layers', 6), ('sparse_infill_density', '20%')))
            check(same and keys and 'Mac' in on_mac and 'Handy' in here and 'Mindestdicke' in shell_hint,
                  'Deck 2, Boden 6, Infill 20 %, Brim 3 mm: hier und am Mac gleiche Bewegungen',
                  f'Bewegungen gleich {same}, Einstellungen im G-Code {keys}, {g_mac.name}')
            qoi = lambda t: re.findall(r'; thumbnail_QOI begin .*?; thumbnail_QOI end', t, re.S)
            png = re.search(r'; thumbnail begin 640x480 ', tm) is not None
            check(len(qoi(th)) == 4 and qoi(th) == qoi(tm) and png and not await page.inner_text('#lsResHint'),
                  'Vorschaubilder fürs Display auch vom Mac (QOI wie vom Handy, PNG 640x480)',
                  re.findall(r'; thumbnail\w* begin (\d+x\d+)', tm))
            await page.click('#lsSend')
            await page.wait_for_function("document.getElementById('toast').classList.contains('show') && "
                                         "!document.getElementById('busy').classList.contains('show')", timeout=60000)
            check(len(PrusaLink.received) == 3 and PrusaLink.received[2]['print'] == '?0',
                  'Am Mac gesliced, an den Drucker gesendet', await page.inner_text('#toast'))
            await page.select_option('#lsTop', '')
            await page.select_option('#lsBottom', '')
            await page.select_option('#lsInfill', '15')
            await page.click('[data-lsbrim="0"]')
            # a printer only the Mac knows (MINI in the test configuration): only "Am Mac slicen"
            await page.select_option('#lsPrn', 'mac:mini')
            locked = await page.is_disabled('#lsSlice') and not await page.is_disabled('#lsMac')
            mini_procs = await page.eval_on_selector_all('#lsProc option', 'o => o.length')
            await page.click('#lsMac')
            await page.wait_for_selector('#lsResult', state='visible', timeout=600000)
            async with page.expect_download() as d:
                await page.click('#lsDownload')
            gm = tmp / ('mini-' + (await d.value).suggested_filename)
            await (await d.value).save_as(gm)
            mini_ok = '; printer_settings_id = Prusa MINI 0.4 nozzle' in gm.read_text()
            check(locked and mini_procs > 0 and mini_ok, 'Nur-Mac-Drucker (MINI): Hier slicen gesperrt, am Mac gesliced',
                  f'gesperrt {locked}, {mini_procs} Profile, G-Code MINI {mini_ok}')
            await page.select_option('#lsPrn', 'coreone')

            # 6b. no Mac yet: "Am Mac slicen" shows the connect form; "Abbrechen" must lead back to
            #     the settings, also when the sheet is opened again (bug of 15.12.2026)
            await page.evaluate("localStorage.setItem('printbridge.slicer', JSON.stringify({url: '', token: '', last: {}, where: 'local'}))")
            await page.reload()
            await page.wait_for_timeout(1500)
            await load_model()
            await open_print()
            await page.click('#lsMac')
            form = await page.is_visible('#printSetup')
            await page.click('#slCancel')
            back = await page.is_visible('#lsSlice') and not await page.is_visible('#printSetup')
            await page.click('#bPrint')                        # close the sheet …
            await page.wait_for_timeout(300)
            await open_print()                                 # … and open it again
            again = await page.is_visible('#lsSlice') and not await page.is_visible('#printSetup')
            check(form and back and again, 'Ohne Mac: Abbrechen in „Mit dem Mac verbinden“ führt zurück zu „Slicen“',
                  f'Maske {form}, zurück {back}, wieder geöffnet {again}')

            # 6c. version 1.1: second printer, profiles, infill pictures, brim, rotation (Mac connected again)
            await page.evaluate(f"localStorage.setItem('printbridge.slicer', JSON.stringify("
                                f"{{url: '{service_url}', token: 'apptest', last: {{}}, where: 'local'}}))")
            await page.reload()
            await page.wait_for_timeout(1500)
            await load_model()
            await open_print()
            await page.wait_for_timeout(1000)                # printers of the Mac arrive in the background
            procs = await page.eval_on_selector_all('#lsProc option', 'o => o.map(x => x.textContent)')
            pats = await page.eval_on_selector_all('[data-lspat]', 'b => b.map(x => x.dataset.lspat + (x.querySelector("svg") ? "+Bild" : ""))')
            brims = await page.eval_on_selector_all('[data-lsbrim]', 'b => b.map(x => x.textContent)')
            gap_hidden = not await page.is_visible('#lsGapRow')
            await page.click('[data-lsbrim="3"]')
            gap_shown = await page.is_visible('#lsGapRow')
            await page.click('[data-lsbrim="0"]')
            check(procs == ['0.10mm FAST DETAIL', '0.15mm STRUCTURAL', '0.15mm SPEED', '0.20mm STRUCTURAL', '0.20mm SPEED']
                  and pats == ['crosshatch+Bild', 'gyroid+Bild', 'adaptivecubic+Bild'] and brims == ['Aus', '3 mm', '5 mm', '10 mm']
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
            await page.click('#lsBedReset')
            back = (await page.input_value('#lsBedF'), await page.is_visible('#lsBedReset'))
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
            hint = await page.inner_text('#lsSendHint')
            check('nicht in der Mac-Konfiguration' in hint and not await page.is_visible('#lsSend')
                  and await page.is_disabled('#lsMac'), 'CORE One L HF ohne Mac-Eintrag: nur Herunterladen, Am Mac slicen gesperrt', hint)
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
