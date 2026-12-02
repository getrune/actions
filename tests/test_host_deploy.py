import json, os, tempfile, time, unittest
from pathlib import Path

from helpers import TestCase, free_port, run

A = "sha256:" + "a" * 64
B = "sha256:" + "b" * 64


class Disk(TestCase):
    def test_thresholds(self):
        self.assertEqual(run("core/disk", {"paths": "/", "warnPercent": "101", "badPercent": "102"}).rows[0]["state"], "ok")
        self.assertEqual(run("core/disk", {"paths": "/", "warnPercent": "0", "badPercent": "101"}).rows[0]["state"], "behind")
        r = run("core/disk", {"paths": "/", "warnPercent": "0", "badPercent": "0", "fail": "true"})
        self.assertEqual((r.code, r.rows[0]["state"]), (1, "bad"))
        self.assertIn("free", r.rows[0]["facts"])

    def test_not_there(self):
        r = run("core/disk", {"paths": "/nothing/here"})
        self.assertEqual(r.rows[0]["state"], "bad")
        self.assertIn("cannot look", r.rows[0]["summary"])


APT = """print('Inst openssl [3.0.2-0ubuntu1.10] (3.0.2-0ubuntu1.12 Ubuntu:22.04/jammy-security [amd64])')
print('Inst vim [2:8.2.1] (2:8.2.2 Ubuntu:22.04/jammy-updates [amd64])')
print('Conf openssl (3.0.2-0ubuntu1.12 Ubuntu:22.04/jammy-security [amd64])')"""


class OsUpdates(TestCase):
    def test_apt(self):
        r = run("core/os-updates", env=self.shims(**{"apt-get": APT}))
        row = r.rows[0]
        self.assertEqual((row["state"], row["facts"]["pending"], row["facts"]["security"]), ("behind", 2, 1), row)
        self.assertEqual(row["body"]["text"], "openssl\nvim")

    def test_up_to_date(self):
        r = run("core/os-updates", env=self.shims(**{"apt-get": "pass"}))
        self.assertEqual((r.rows[0]["state"], r.rows[0]["summary"]), ("ok", "up to date"))

    def test_dnf(self):
        dnf = """if 'check-update' in sys.argv:
    print('openssl.x86_64   3.1-2.fc39   updates'); print('vim.x86_64   9.1-1.fc39   updates'); sys.exit(100)
print('FEDORA-2024-abc Moderate/Sec. openssl-3.1-2.fc39.x86_64')"""
        row = run("core/os-updates", env=self.shims(**{"apt-get": None, "dnf": dnf})).rows[0]
        self.assertEqual((row["state"], row["facts"]["manager"], row["facts"]["pending"], row["facts"]["security"]), ("behind", "dnf", 2, 1), row)

    def test_apk(self):
        apk = "print('Installed:     Available:'); print('curl-8.5.0-r0   < 8.9.1-r0')"
        row = run("core/os-updates", env=self.shims(**{"apt-get": None, "dnf": None, "yum": None, "apk": apk})).rows[0]
        self.assertEqual((row["state"], row["facts"]["manager"], row["facts"]["pending"]), ("behind", "apk", 1), row)

    def test_none(self):
        r = run("core/os-updates", env=self.shims(**{"apt-get": None, "dnf": None, "yum": None, "apk": None}))
        self.assertEqual(r.code, 1)
        self.assertIn("none of apt", r.err)


SYSTEMCTL = """
log = os.environ['LOG']
args = [a for a in sys.argv[1:] if a != '--user']
open(log, 'a').write(' '.join(sys.argv[1:]) + '\\n')
units = {'nginx': ('loaded', 'active', 'running'), 'db': ('loaded', 'failed', 'failed'), 'missing': ('not-found', 'inactive', 'dead')}
if args[0] == 'restart':
    sys.exit(0)
load, active, sub = units[args[1]]
print(f'LoadState={load}'); print(f'ActiveState={active}'); print(f'SubState={sub}'); print('Description=' + args[1].title())
"""


class Systemd(TestCase):
    def setUp(self):
        self.log = tempfile.mktemp()
        self.env = {**self.shims(systemctl=SYSTEMCTL), "LOG": self.log}

    def test_status(self):
        r = run("core/systemd", {"units": "nginx db missing"}, env=self.env)
        self.assertEqual([x["state"] for x in r.rows], ["ok", "bad", "bad"])
        self.assertEqual(r.row("missing")["summary"], "no such unit")

    def test_restart_as_the_user(self):
        r = run("core/systemd", {"units": "nginx", "action": "restart", "user": "true", "timeout": "5"}, env=self.env)
        self.assertEqual((r.code, r.rows[0]["state"]), (0, "ok"), r.err)
        self.assertIn("--user restart nginx", Path(self.log).read_text())


class BackupAge(TestCase):
    def test_ages(self):
        d = Path(tempfile.mkdtemp())
        old, new, empty = d / "db-1.sql.gz", d / "db-2.sql.gz", d / "empty" / "x.gz"
        empty.parent.mkdir()
        for f, data, hours in ((old, b"x" * 10, 50), (new, b"x" * 10, 2), (empty, b"", 1)):
            f.write_bytes(data)
            t = time.time() - hours * 3600
            os.utime(f, (t, t))
        r = run("core/backup-age", {"patterns": f"{d}/db-*.sql.gz {d}/empty/*.gz {d}/none-*", "maxHours": "26", "minBytes": "1"})
        self.assertEqual([x["state"] for x in r.rows], ["ok", "bad", "bad"])
        self.assertEqual(r.rows[0]["facts"]["file"], str(new))
        self.assertIn("0 bytes", r.rows[1]["summary"])
        self.assertEqual(r.rows[2]["summary"], "no file")
        self.assertIn("hours old", run("core/backup-age", {"patterns": str(old), "maxHours": "26"}).rows[0]["summary"])


def deployment(name, want, updated, ready, available, stuck=False, generation=1, observed=1):
    conditions = [{"type": "Progressing", "reason": "ProgressDeadlineExceeded", "message": "timed out"}] if stuck else []
    return {"kind": "Deployment", "metadata": {"name": name, "generation": generation},
            "spec": {"replicas": want, "template": {"spec": {"containers": [{"name": "app", "image": f"{name}:1"}]}}},
            "status": {"observedGeneration": observed, "replicas": want, "updatedReplicas": updated, "readyReplicas": ready,
                       "availableReplicas": available, "conditions": conditions}}


KUBECTL = """
calls = os.environ['CALLS']; n = len(open(calls).read()) if os.path.exists(calls) else 0
open(calls, 'a').write('x')
docs = json.loads(os.environ['DEPLOYMENTS'])
print(json.dumps({'kind': 'List', 'items': docs[min(n, len(docs) - 1)]}))
"""


class K8sRollout(TestCase):
    def kubectl(self, *states):
        return {**self.shims(kubectl=KUBECTL), "CALLS": tempfile.mktemp(), "DEPLOYMENTS": json.dumps(list(states))}

    def test_states(self):
        env = self.kubectl([deployment("web", 3, 3, 3, 3), deployment("api", 3, 1, 2, 2), deployment("jobs", 2, 1, 1, 1, stuck=True)])
        r = run("core/k8s-rollout", {"namespace": "shop"}, env=env)
        self.assertEqual((r.row("shop/web")["state"], r.row("shop/api")["state"], r.row("shop/jobs")["state"]), ("ok", "busy", "bad"))
        self.assertEqual(r.row("shop/web")["facts"]["image"], "web:1")

    def test_waits_until_it_is_rolled_out(self):
        env = self.kubectl([deployment("web", 2, 1, 1, 1)], [deployment("web", 2, 2, 2, 2)])
        r = run("core/k8s-rollout", {"wait": "30"}, env=env)
        self.assertEqual((r.code, r.rows[0]["state"]), (0, "ok"), r.err)

    def test_gives_up(self):
        r = run("core/k8s-rollout", {"wait": "1"}, env=self.kubectl([deployment("web", 2, 1, 1, 1)]))
        self.assertEqual(r.code, 1)
        self.assertIn("not rolled out", r.err)


DOCKER = """
a = sys.argv[1:]
if a[0] == 'ps':
    print('web')
elif a[0] == 'inspect':
    print(os.environ['IMAGE'] + ' sha256:imageid')
else:
    print(json.dumps([os.environ['IMAGE'].rsplit(':', 1)[0] + '@' + os.environ['RUNNING']]))
"""


class ImageDrift(TestCase):
    def registry(self, digest):
        """A registry that asks for a token first, as Docker Hub does."""
        def handler(path, body):
            if path.startswith("/token"):
                return 200, json.dumps({"token": "t0k"})
            last = s.requests[-1][2]
            if last.get("Authorization") != "Bearer t0k":
                return 401, "", {"WWW-Authenticate": f'Bearer realm="http://127.0.0.1:{s.port}/token",service="reg",scope="repository:team/app:pull"'}
            return 200, "", {"Docker-Content-Digest": digest}
        s = self.serve(handler)
        return s

    def drift(self, running, now, image=None, inputs=None, env=None):
        s = self.registry(now)
        image = image or f"127.0.0.1:{s.port}/team/app:1.0"
        r = run("core/image-drift", inputs or {}, env={**self.shims(docker=DOCKER), "IMAGE": image, "RUNNING": running, **(env or {})})
        return r, s

    def test_the_same(self):
        r, _ = self.drift(A, A)
        self.assertEqual((r.code, r.rows[0]["state"]), (0, "ok"), r.err)
        self.assertEqual(r.rows[0]["facts"]["tag"], A)

    def test_moved_on(self):
        r, _ = self.drift(A, B, inputs={"fail": "true"})
        self.assertEqual((r.rows[0]["state"], r.rows[0]["summary"]), ("behind", "1.0 has moved on"))

    def test_pinned(self):
        r, s = self.drift(A, B, image=f"127.0.0.1:{free_port()}/team/app@{A}")
        self.assertEqual((r.rows[0]["state"], r.rows[0]["summary"]), ("ok", "pinned to a digest"))

    def test_logs_in_for_its_token(self):
        r, s = self.drift(A, A, env={"DOCKER_USERNAME": "me", "DOCKER_PASSWORD": "pw"})
        token = next(h for m, p, h in s.requests if p.startswith("/token"))
        self.assertTrue(token.get("Authorization", "").startswith("Basic "))
        self.assertNotIn("pw", r.out + r.err)

    def test_registry_down(self):
        image = f"127.0.0.1:{free_port()}/team/app:1.0"
        r = run("core/image-drift", env={**self.shims(docker=DOCKER), "IMAGE": image, "RUNNING": A})
        self.assertEqual(r.rows[0]["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
