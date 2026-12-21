#!/usr/bin/env python3
"""Local test server for the Mini-Slicer page (Mac only, 127.0.0.1).
Sends the cross-origin isolation headers that SharedArrayBuffer (threads) needs; in the app the
service worker adds them. PUT /results/<name> stores a test result in ~/Projekte/slicer-tests/browser/.
usage: serve.py DIR [PORT]"""
import http.server, os, sys

ROOT = os.path.abspath(sys.argv[1])
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8765
RESULTS = os.path.expanduser('~/Projekte/slicer-tests/browser')

class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)
    def end_headers(self):
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()
    def do_PUT(self):
        name = os.path.basename(self.path)
        if not self.path.startswith('/results/') or not name:
            self.send_error(404); return
        os.makedirs(RESULTS, exist_ok=True)
        with open(os.path.join(RESULTS, name), 'wb') as f:
            f.write(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(204); self.end_headers()
    def log_message(self, *a):
        pass

Handler.extensions_map['.wasm'] = 'application/wasm'
Handler.extensions_map['.js'] = 'text/javascript'
Handler.extensions_map['.mjs'] = 'text/javascript'
http.server.ThreadingHTTPServer(('127.0.0.1', PORT), Handler).serve_forever()
