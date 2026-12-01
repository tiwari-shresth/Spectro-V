"""Measure localhost HTTP request + response decode, not model inference or browser rendering."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import urlopen
import json
import math

from app import Handler, Server
from engine import CASES


def main(samples=30):
    if samples < 1:
        raise ValueError('Need at least one sample')
    with TemporaryDirectory() as temp, Server(('127.0.0.1', 0), Path(temp)/'demo.json') as server:
        Handler.log_message = lambda *args: None
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        results = {}
        try:
            for name, *keys, status, answer in CASES:
                url = f'http://127.0.0.1:{server.server_port}/api/query?' + urlencode(dict(
                    zip(('entity','attribute','context','as_of'),keys)))
                measurements = []
                for _ in range(samples + 3):
                    start = perf_counter()
                    with urlopen(url, timeout=3) as resp:
                        payload = json.load(resp)
                    measurements.append((perf_counter()-start)*1000)
                    if (payload['status'], payload['answer']) != (status, answer):
                        raise RuntimeError('Unexpected result in ' + name)
                values = sorted(measurements[3:])
                results[name] = dict(samples=len(values), median_ms=round(median(values),3),
                    p95_ms=round(values[math.ceil(.95*len(values))-1],3), runtime_model_tokens=None)
        finally:
            server.shutdown()
            worker.join(timeout=2)
    print(json.dumps({'scope':'Local HTTP request plus JSON decode; 3 warmups per case; no browser or model',
                      'cases':results},indent=2))


if __name__ == '__main__':
    main()
