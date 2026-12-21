#!/usr/bin/env python3
"""Runs the phone self test (selbsttest/index.html) in Chrome without a window on the Mac,
served like GitHub Pages (plain files, isolation only through the app's service worker).
Prints the report as JSON; exit code = number of failed checks.

usage: ~/Projekte/tools/apptest-venv/bin/python selbsttest/selbsttest-mac.py [--cores N]
"""
import asyncio, http.server, json, os, socket, sys, threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]          # print-bridge
CHROME = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
CORES = int(sys.argv[sys.argv.index('--cores') + 1]) if '--cores' in sys.argv else 0


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]
    Quiet.extensions_map['.wasm'] = 'application/wasm'
    Quiet.extensions_map['.js'] = 'text/javascript'
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', port),
                                          lambda *a, **kw: Quiet(*a, directory=str(REPO.parent), **kw))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return port


async def main():
    from playwright.async_api import async_playwright
    port = serve()
    url = f'http://127.0.0.1:{port}/{REPO.name}/selbsttest/'
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, headless=True)
        ctx = await b.new_context()
        page = await ctx.new_page()
        page.on('console', lambda m: m.type == 'error' and print('console:', m.text, file=sys.stderr))
        page.on('pageerror', lambda e: print('pageerror:', e, file=sys.stderr))
        if CORES:
            await page.add_init_script(f"Object.defineProperty(navigator,'hardwareConcurrency',{{get:()=>{CORES}}})")
        await page.goto(url)
        await page.wait_for_function('navigator.serviceWorker.controller || document.querySelector("#rl")', timeout=60000)
        await page.reload()
        await page.wait_for_function('self.crossOriginIsolated', timeout=30000)
        print('isolated, start', file=sys.stderr, flush=True)
        await page.click('#go')
        last = ''
        for _ in range(1200):
            if await page.evaluate('!!window.__report'):
                break
            st = await page.evaluate('document.getElementById("status").textContent + " " + document.getElementById("bar").value')
            if st != last:
                print('  ', st, file=sys.stderr, flush=True); last = st
            await asyncio.sleep(0.5)
        rep = await page.evaluate('window.__report')
        await b.close()
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    return sum(1 for r in rep['results'] if r.get('ok') is False)


sys.exit(asyncio.run(main()))
