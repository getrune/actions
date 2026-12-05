"""The service the systemd example deploys: says which release it is, and /health.

Standard library only. PORT is where it listens; RELEASE is the commit it was
deployed from, which the unit sets.
"""
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Hello(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"service": "hello", "release": os.environ.get("RELEASE", "unknown")}
        if self.path == "/health":
            body = {"ok": True}
        data = json.dumps(body).encode() + b"\n"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8090"))), Hello).serve_forever()
