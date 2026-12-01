# SPDX-License-Identifier: GPL-3.0-or-later
"""Loopback-only preview server. No hardware access or automatic connection."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from preview import prepare, MAX_SOURCE

ROOT = Path(__file__).parent

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Never log uploads, user filenames, or device identifiers.

    def reply(self, status, data, mime='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def trusted(self, post=False):
        expected = f'127.0.0.1:{self.server.server_port}'
        return self.headers.get('Host') == expected and (not post or self.headers.get('Origin') == f'http://{expected}')

    def do_GET(self):
        if not self.trusted():
            return self.reply(403, b'{}')
        names = {'/NOTICE': ('THIRD_PARTY_NOTICES.md', 'text/plain; charset=utf-8'), '/LICENSE': ('../LICENSE', 'text/plain; charset=utf-8'), '/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                 '/advanced.js': ('advanced.js', 'text/javascript'), '/bluetooth.js': ('bluetooth.js', 'text/javascript'), '/simulation.js': ('simulation.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'),
                 '/fixtures/travel.svg': ('fixtures/travel.svg', 'image/svg+xml'),
                 '/fixtures/vinyl.svg': ('fixtures/vinyl.svg', 'image/svg+xml')}
        entry = names.get(self.path)
        if not entry:
            return self.reply(404, b'{}')
        self.reply(200, (ROOT / entry[0]).read_bytes(), entry[1])

    def do_POST(self):
        if self.path != '/preview' or not self.trusted(post=True) or self.headers.get('Content-Type') != 'application/json':
            return self.reply(403, b'{"error":"Request refused"}')
        try:
            count = int(self.headers.get('Content-Length', '0'))
            if not 0 < count <= MAX_SOURCE*2:
                raise ValueError('Upload is too large.')
            result = prepare(json.loads(self.rfile.read(count)))
            self.reply(200, json.dumps(result, allow_nan=False).encode())
        except Exception as exc:
            self.reply(400, json.dumps({'error': str(exc)}).encode())

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    print(f'OpenCutter preview: http://127.0.0.1:{args.port} (no automatic Bluetooth access)', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
