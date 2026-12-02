"""Runs an action's script as Rune does, and checks what it reports."""
import http.server, json, os, shutil, socket, ssl, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent  # rune.py: what Rune's agent gives every command as rune

STATES = {"ok", "busy", "behind", "unknown", "bad"}


class Result:
    def __init__(self, code, rows, outputs, out, err):
        self.code, self.rows, self.outputs, self.out, self.err = code, rows, outputs, out, err

    def row(self, id):
        return next(r for r in self.rows if r["id"] == id)


def run(name, inputs=None, env=None, timeout=60):
    """Runs <pack>/<name>.py with these inputs as Rune does: $RUNE_REPORT, $RUNE_OUTPUT, and rune on PYTHONPATH."""
    script = (ROOT / f"{name}.py").read_text()
    with tempfile.TemporaryDirectory() as work:
        report, output = Path(work, "report"), Path(work, "output")
        e = {k: v for k, v in os.environ.items() if not k.startswith("INPUT_")}
        e.update({"RUNE_REPORT": str(report), "RUNE_OUTPUT": str(output), "RUNE_WORK": work, "RUNE_RUN_ID": "7", "PYTHONPATH": str(HERE)})
        e.update({"INPUT_" + k.upper(): str(v) for k, v in (inputs or {}).items()})
        e.update(env or {})
        p = subprocess.run([sys.executable, "-c", script], env=e, cwd=work, capture_output=True, text=True, timeout=timeout)
        rows = [json.loads(l) for l in report.read_text().splitlines()] if report.exists() else []
        outputs = dict(l.split("=", 1) for l in output.read_text().splitlines()) if output.exists() else {}
    for r in rows:
        valid(r)
    return Result(p.returncode, rows, outputs, p.stdout, p.stderr)


def valid(r):
    """What Rune's report.Parse takes."""
    assert r.get("id") and len(r["id"]) <= 200, r
    assert r.get("state") in STATES, r
    assert r.get("url", "http://x").startswith(("http://", "https://")), r
    facts = r.get("facts", {})
    assert len(facts) <= 20 and all(isinstance(v, (str, int, float, bool)) for v in facts.values()), r
    if "body" in r:
        assert r["body"]["format"] in ("sql", "diff", "text"), r


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """An HTTP(S) server on 127.0.0.1 in a thread. handler(path, body) -> (status, text)."""

    def __init__(self, handler, cert=None):
        outer = self
        self.posts, self.requests = [], []

        class H(http.server.BaseHTTPRequestHandler):
            def answer(self, body=b""):
                outer.requests.append((self.command, self.path, dict(self.headers)))
                status, text, *headers = handler(self.path, body)
                self.send_response(status)
                for k, v in (headers[0] if headers else {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(text.encode())

            def do_GET(self):
                self.answer()

            def do_HEAD(self):
                self.answer()

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.posts.append((self.path, body))
                self.answer(body)

            def log_message(self, *a):
                pass

        class Quiet(http.server.ThreadingHTTPServer):
            def handle_error(self, request, address):
                pass  # a check that only shakes hands, as core/tls does, hangs up first

        self.httpd = Quiet(("127.0.0.1", 0), H)
        if cert:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert.cert, cert.key)
            self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class Cert:
    """A self-signed certificate for localhost, valid for days, made with openssl."""

    def __init__(self, days):
        self.dir = tempfile.mkdtemp()
        self.cert, self.key = os.path.join(self.dir, "cert.pem"), os.path.join(self.dir, "key.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", str(days), "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost", "-keyout", self.key, "-out", self.cert],
                       check=True, capture_output=True)

    @property
    def trusted(self):
        """The environment that trusts it, and only it."""
        return {"SSL_CERT_FILE": self.cert}


class TestCase(unittest.TestCase):
    def serve(self, handler, cert=None):
        s = Server(handler, cert)
        self.addCleanup(s.close)
        return s

    def shims(self, **programs):
        """A PATH whose programs, first, are these Python scripts, given their arguments in sys.argv.
        A program given None is left out, even from the system's. Returns {"PATH": ...} for run(env=)."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        hidden = {name for name, src in programs.items() if src is None}
        for name, src in programs.items():
            if src is not None:
                p = Path(d, name)
                p.write_text(f"#!{sys.executable}\nimport json, os, sys\n{src}\n")
                p.chmod(0o755)
        # The system's PATH, without folders that have a program meant to be missing.
        rest = [x for x in os.environ["PATH"].split(os.pathsep) if not any(Path(x, h).exists() for h in hidden)]
        return {"PATH": os.pathsep.join([d] + rest)}
