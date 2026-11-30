"""Local proxy so Phoenix's Gemini client can use a Vertex AI express-mode key.

Phoenix's Google provider calls the Gemini Developer API
(`/v1beta/models/{model}:{method}`), which blocks express-mode keys. Vertex accepts the
same request body at `/v1/publishers/google/models/{model}:{method}`. This proxy maps one
path to the other and adds the key itself, read from `.env`, so Phoenix only ever stores
a placeholder.

    python tools/phoenix/vertex_proxy.py        # listens on 127.0.0.1:8787 only

It logs method, model and status; never headers, bodies or the key.
"""
from __future__ import annotations

import random
import re
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from failattr.config import gemini_api_key

HOST, PORT = "127.0.0.1", 8787
VERTEX = "https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:{method}"
PATH = re.compile(r"^/v1(?:beta|alpha)?/models/(?P<model>[\w.\-]+):(?P<method>\w+)(?:\?(?P<query>.*))?$")
CHUNK_BYTES = 8192
TIMEOUT_S = 600
MAX_ATTEMPTS = 8
MAX_BACKOFF_S = 60.0
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class VertexProxy(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        match = PATH.match(self.path)
        if not match:
            self.send_error(404, "only models/{model}:{method} is proxied")
            return
        url = VERTEX.format(model=match["model"], method=match["method"])
        if match["query"]:
            url += "?" + match["query"]
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        upstream = send_with_retries(url, body)
        with upstream:
            self.send_response(upstream.status if hasattr(upstream, "status") else upstream.code)
            self.send_header("Content-Type", upstream.headers.get("Content-Type", "application/json"))
            self.end_headers()
            while chunk := upstream.read1(CHUNK_BYTES) if hasattr(upstream, "read1") else upstream.read(CHUNK_BYTES):
                self.wfile.write(chunk)
                self.wfile.flush()

    def log_message(self, format: str, *args) -> None:  # noqa: A002 (BaseHTTPRequestHandler's signature)
        match = PATH.match(self.path)
        what = f"{match['model']}:{match['method']}" if match else "unmatched path"
        print(f"[vertex-proxy] {self.command} {what} -> {args[1] if len(args) > 1 else ''}", file=sys.stderr)


def send_with_retries(url: str, body: bytes):
    """Rate limits and server errors are retried here, as the Black Box's own client does;
    PXI's client gives up on the first 429. Retries happen before any byte reaches Phoenix."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, data=body, method="POST", headers={
            "Content-Type": "application/json", "x-goog-api-key": gemini_api_key()})
        try:
            return urllib.request.urlopen(request, timeout=TIMEOUT_S)
        except urllib.error.HTTPError as error:
            if error.code not in RETRY_STATUS or attempt == MAX_ATTEMPTS:
                return error
            error.close()
        wait = min(MAX_BACKOFF_S, 2 ** attempt) + random.uniform(0, 1)
        print(f"[vertex-proxy] busy, retry {attempt}/{MAX_ATTEMPTS - 1} in {wait:.0f}s", file=sys.stderr)
        time.sleep(wait)
    raise AssertionError("unreachable")


if __name__ == "__main__":
    if not gemini_api_key():
        sys.exit("no Gemini key found (set expresskey in .env)")
    print(f"[vertex-proxy] listening on http://{HOST}:{PORT}", file=sys.stderr)
    ThreadingHTTPServer((HOST, PORT), VertexProxy).serve_forever()
