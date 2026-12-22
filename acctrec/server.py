"""Tiny dependency-free web UI + JSON API. python -m acctrec.server [--port 8080]"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import pipeline

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "sample"
MAX_BODY = 5 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (ROOT / "static" / "index.html").read_bytes(), "text/html")
        elif self.path == "/api/health":
            self._send(200, '{"status":"ok"}')
        elif self.path == "/api/sample":
            self._send(200, json.dumps({
                "crm": (SAMPLE / "crm_export.csv").read_text(encoding="utf-8"),
                "universe": (SAMPLE / "market_universe.csv").read_text(encoding="utf-8")}))
        else:
            self._send(404, '{"error":"not found"}')

    def do_POST(self):
        if self.path != "/api/reconcile":
            return self._send(404, '{"error":"not found"}')
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > MAX_BODY:
                return self._send(413, '{"error":"body missing or larger than 5 MB"}')
            body = json.loads(self.rfile.read(n))
            result = pipeline.run(body.get("crm", ""), body.get("universe", ""))
            self._send(200, pipeline.to_json(result))
        except pipeline.IngestError as e:
            self._send(422, json.dumps({"error": str(e)}))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send(400, '{"error":"invalid JSON body"}')

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser(prog="account-reconciler-web")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()
    print(f"serving on http://{a.host}:{a.port}")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
