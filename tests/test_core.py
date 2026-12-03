import json, socket, threading, time, unittest

from helpers import Cert, TestCase, free_port, run


def pages(path, body):
    if path == "/slow":
        time.sleep(0.3)
    return {"/": (200, "hello"), "/slow": (200, "slow"), "/broken": (500, "oops")}.get(path, (404, "no"))


class Http(TestCase):
    def test_answers(self):
        s = self.serve(pages)
        base = f"http://127.0.0.1:{s.port}"
        r = run("core/http", {"urls": f"{base}/, {base}/broken {base}/missing", "contains": "hello"})
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual([x["state"] for x in r.rows], ["ok", "bad", "bad"])
        self.assertEqual(r.row(f"{base}/")["facts"]["status"], 200)
        self.assertIn("status 500", r.row(f"{base}/broken")["summary"])

    def test_statuses_text_and_time(self):
        s = self.serve(pages)
        base = f"http://127.0.0.1:{s.port}"
        self.assertEqual(run("core/http", {"urls": f"{base}/broken", "status": "200,5xx"}).rows[0]["state"], "ok")
        self.assertIn("without", run("core/http", {"urls": f"{base}/", "contains": "bye"}).rows[0]["summary"])
        self.assertIn("more than", run("core/http", {"urls": f"{base}/slow", "maxMs": "100"}).rows[0]["summary"])

    def test_no_answer_and_fail(self):
        url = f"http://127.0.0.1:{free_port()}/"
        r = run("core/http", {"urls": url, "timeout": "2"})
        self.assertEqual((r.code, r.rows[0]["state"]), (0, "bad"))
        self.assertEqual(run("core/http", {"urls": url, "timeout": "2", "fail": "true"}).code, 1)

    def test_refuses_what_is_not_an_address(self):
        r = run("core/http", {"urls": "example.com"})
        self.assertEqual(r.code, 1)
        self.assertIn("not an http", r.err)


class Tls(TestCase):
    def test_expiry(self):
        for days, state in ((90, "ok"), (20, "behind"), (3, "bad")):
            cert = Cert(days)
            s = self.serve(pages, cert)
            r = run("core/tls", {"hosts": f"localhost:{s.port}"}, env=cert.trusted)
            row = r.rows[0]
            self.assertEqual(row["state"], state, row)
            self.assertIn(row["facts"]["days"], (days - 1, days))
            self.assertEqual(row["facts"]["subject"], "localhost")

    def test_untrusted(self):
        s = self.serve(pages, Cert(90))
        r = run("core/tls", {"hosts": f"localhost:{s.port}", "fail": "true"}, env={"SSL_CERT_FILE": "/nonexistent"})
        self.assertEqual((r.code, r.rows[0]["state"]), (1, "bad"))
        self.assertIn("not trusted", r.rows[0]["summary"])


class Dns(TestCase):
    def test_resolves(self):
        r = run("core/dns", {"names": "localhost", "type": "A", "expect": "127.0.0.1"})
        self.assertEqual(r.rows[0]["state"], "ok", r.rows)

    def test_wrong_or_missing(self):
        r = run("core/dns", {"names": "localhost nothing.invalid", "type": "A", "expect": "10.9.9.9"})
        self.assertEqual([x["state"] for x in r.rows], ["bad", "bad"])
        self.assertIn("not 10.9.9.9", r.row("localhost")["summary"])


class Tcp(TestCase):
    def test_ports(self):
        listening = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listening.close)
        up, down = f"127.0.0.1:{listening.getsockname()[1]}", f"127.0.0.1:{free_port()}"
        r = run("core/tcp", {"targets": f"{up},{down}", "timeout": "2"})
        self.assertEqual((r.row(up)["state"], r.row(down)["state"]), ("ok", "bad"))
        self.assertEqual(run("core/tcp", {"targets": "nonsense"}).code, 1)


class Wait(TestCase):
    def test_waits_until_it_answers(self):
        port = free_port()

        def open_later():
            time.sleep(1.5)
            srv = socket.create_server(("127.0.0.1", port))
            self.addCleanup(srv.close)

        threading.Thread(target=open_later).start()
        r = run("core/wait", {"target": f"127.0.0.1:{port}", "timeout": "20", "interval": "1"})
        self.assertEqual(r.code, 0, r.err)
        self.assertGreaterEqual(r.rows[0]["facts"]["tries"], 2)

    def test_gives_up(self):
        r = run("core/wait", {"target": f"http://127.0.0.1:{free_port()}/", "timeout": "2", "interval": "1"})
        self.assertEqual((r.code, r.rows[-1]["state"]), (1, "bad"))
        self.assertIn("did not answer", r.err)

    def test_waits_for_each(self):
        up, later = socket.create_server(("127.0.0.1", 0)), free_port()
        self.addCleanup(up.close)

        def open_later():
            time.sleep(1.5)
            srv = socket.create_server(("127.0.0.1", later))
            self.addCleanup(srv.close)

        threading.Thread(target=open_later).start()
        first = f"127.0.0.1:{up.getsockname()[1]}"
        r = run("core/wait", {"target": f"{first}, 127.0.0.1:{later} {first}", "timeout": "20", "interval": "1"})
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual([(x["id"], x["state"]) for x in r.rows], [(first, "ok"), (f"127.0.0.1:{later}", "ok")])
        self.assertEqual(r.rows[0]["facts"]["tries"], 1)

    def test_says_which_did_not_answer(self):
        up, gone = socket.create_server(("127.0.0.1", 0)), f"127.0.0.1:{free_port()}"
        self.addCleanup(up.close)
        r = run("core/wait", {"target": f"127.0.0.1:{up.getsockname()[1]} {gone}", "timeout": "2", "interval": "1"})
        self.assertEqual((r.code, [x["state"] for x in r.rows]), (1, ["ok", "bad"]))
        self.assertIn(gone, r.err)

    def test_nothing_to_wait_for(self):
        r = run("core/wait", {"target": ""})
        self.assertEqual((r.code, r.rows), (0, []), r.err)
        self.assertIn("Nothing to wait for", r.out)


class Notify(TestCase):
    def test_posts_without_saying_the_address(self):
        cert = Cert(90)
        s = self.serve(lambda path, body: (200, "ok"), cert)
        hook = f"https://localhost:{s.port}/hooks/SECRET-TOKEN"
        for fmt, key in (("slack", "text"), ("discord", "content"), ("json", "message")):
            r = run("core/notify", {"message": "Deployed", "format": fmt}, env={**cert.trusted, "WEBHOOK_URL": hook})
            self.assertEqual(r.code, 0, r.err)
            self.assertEqual(json.loads(s.posts[-1][1])[key], "Deployed")
            self.assertNotIn("SECRET-TOKEN", r.out + r.err)

    def test_refusals(self):
        self.assertIn("is not set", run("core/notify", {"message": "x"}, env={"WEBHOOK_URL": ""}).err)
        self.assertIn("https://", run("core/notify", {"message": "x"}, env={"WEBHOOK_URL": "http://h/x"}).err)
        cert = Cert(90)
        s = self.serve(lambda path, body: (403, "no"), cert)
        r = run("core/notify", {"message": "x", "variable": "HOOK"}, env={**cert.trusted, "HOOK": f"https://localhost:{s.port}/SECRET"})
        self.assertEqual(r.code, 1)
        self.assertIn("refused it: 403", r.err)
        self.assertNotIn("SECRET", r.err)


if __name__ == "__main__":
    unittest.main()
