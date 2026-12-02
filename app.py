"""Run a local, network-independent MemoryMesh demo."""
import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

from engine import CASES, Claim, Mesh, parse_question, seed_demo

ROOT = Path(__file__).resolve().parent


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, state):
        self.state = state
        self.lock = RLock()
        self.mesh = Mesh(Claim(**item) for item in json.loads(state.read_text())) if state.exists() else seed_demo()
        super().__init__(address, Handler)

    def save(self):
        temp = self.state.with_suffix(self.state.suffix + '.tmp')
        temp.write_text(json.dumps([asdict(c) for c in self.mesh.claims], indent=2), encoding='utf-8')
        temp.replace(self.state)


class Handler(BaseHTTPRequestHandler):
    def reply(self, payload, code=200, content_type='application/json'):
        body = json.dumps(payload, allow_nan=False).encode() if content_type == 'application/json' else payload
        self.send_response(code)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        start = perf_counter()
        url = urlsplit(self.path)
        try:
            if url.path == '/':
                return self.reply((ROOT / 'index.html').read_bytes(), content_type='text/html')
            with self.server.lock:
                if url.path == '/api/graph':
                    return self.reply(self.server.mesh.graph())
                if url.path == '/api/cases':
                    return self.reply([dict(zip(
                        ('name','entity','attribute','context','as_of','status','answer'), c)) for c in CASES])
                if url.path == '/api/query':
                    args = {k:v[0] for k,v in parse_qs(url.query).items()}
                    if 'question' in args:
                        if len(args) != 1:
                            raise ValueError('Send either a question or structured fields.')
                        args = parse_question(args['question'])
                    result = self.server.mesh.query(**args)
                    return self.reply(result | {"parsed_query": args} | {"server_ms": round((perf_counter()-start)*1000, 3)})
            return self.reply({'error': 'Not found'}, 404)
        except (ValueError, TypeError) as e:
            return self.reply({'error': str(e)}, 400)

    def do_POST(self):
        if self.path != '/api/claims':
            return self.reply({'error': 'Not found'}, 404)
        if self.headers.get_content_type() != 'application/json':
            return self.reply({'error': 'Send application/json.'}, 415)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 12000:
                return self.reply({'error': 'Invalid request size.'}, 400)
            args = json.loads(self.rfile.read(size))
            with self.server.lock:
                old = self.server.mesh
                working = Mesh(old.claims)
                result = working.ingest(**args)
                if result['decision'] != 'duplicate':
                    self.server.mesh = working
                    try:
                        self.server.save()
                    except OSError:
                        self.server.mesh = old
                        return self.reply({'error': 'Could not write local state.'}, 500)
            return self.reply(result, 201 if result['decision'] != 'duplicate' else 200)
        except (ValueError, TypeError) as e:
            return self.reply({'error': str(e)}, 400)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--state', type=Path, default=ROOT / 'local-state.json')
    args = parser.parse_args()
    with Server(('127.0.0.1', args.port), args.state) as server:
        print(f'MemoryMesh listening at http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
