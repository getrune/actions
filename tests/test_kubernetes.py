import os, tempfile, unittest
from pathlib import Path

from helpers import HERE, ROOT, TestCase, run

LIB = str(ROOT / "kubernetes" / "lib")

# kubectl diff names the temporary files it compares, which differ each time.
KUBECTL = r'''
import random
args = sys.argv[1:]
log = os.environ["SHIM_LOG"]
with open(log, "a") as f:
    f.write(" ".join(args) + "\n")
if "diff" in args:
    if os.environ.get("SHIM_SAME"):
        sys.exit(0)
    n = random.randint(1, 10**9)
    print(f"diff -u -N /tmp/LIVE-{n}/apps.v1.Deployment.shop.web /tmp/MERGED-{n}/apps.v1.Deployment.shop.web")
    print(f"--- /tmp/LIVE-{n}/apps.v1.Deployment.shop.web\t2026-12-08 10:00:00")
    print(f"+++ /tmp/MERGED-{n}/apps.v1.Deployment.shop.web\t2026-12-08 10:00:01")
    print("@@ -6,7 +6,7 @@")
    print("-  replicas: 2")
    print("+  replicas: " + os.environ.get("SHIM_REPLICAS", "4"))
    print(f"diff -u -N /tmp/LIVE-{n}/v1.ConfigMap.shop.web-config /tmp/MERGED-{n}/v1.ConfigMap.shop.web-config")
    print(f"--- /tmp/LIVE-{n}/v1.ConfigMap.shop.web-config\t2026-12-08 10:00:00")
    print(f"+++ /tmp/MERGED-{n}/v1.ConfigMap.shop.web-config\t2026-12-08 10:00:01")
    print("@@ -0,0 +1,3 @@")
    print("+apiVersion: v1")
    print("+kind: ConfigMap")
    sys.exit(int(os.environ.get("SHIM_DIFF_EXIT", "1")))
if "apply" in args:
    print("deployment.apps/web configured")
'''

HELM = r'''
args = sys.argv[1:]
with open(os.environ["SHIM_LOG"], "a") as f:
    f.write(" ".join(args) + "\n")
if args[0] == "template":
    print("kind: Secret\ndata:\n  password: c3VwZXItc2VjcmV0")
elif args[0] == "diff":
    print("shop, web, Deployment (apps) has changed:")
    print("  # Source: shop/templates/deployment.yaml")
    print("-   replicas: 2")
    print("+   replicas: 4")
    print("shop, web-db, Secret (v1) has been added:")
    print("+ data:")
    print("+   password: '++++++++ # (14 bytes)'")
    sys.exit(2)
'''


class Kubectl(TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "k8s").mkdir()
        (self.dir / "k8s" / "deployment.yaml").write_text("kind: Deployment\n")
        (self.dir / "k8s" / "secret.yaml").write_text("kind: Secret\nstringData: {password: super-secret}\n")
        (self.dir / "k8s" / "README.md").write_text("not a manifest\n")
        self.log = self.dir / "log"

    def go(self, mode="plan", **env):
        e = {**self.shims(kubectl=KUBECTL), "PYTHONPATH": os.pathsep.join([str(HERE), LIB]), "SHIM_LOG": str(self.log), **env}
        return run("kubernetes/kubectl", {"path": str(self.dir / "k8s"), "namespace": "shop", "mode": mode}, env=e)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_plan(self):
        r = self.go()
        self.assertEqual(r.code, 0, r.err)
        web, cm, summary = r.row("kubectl:apps.v1.Deployment.shop.web"), r.row("kubectl:v1.ConfigMap.shop.web-config"), r.row("kubectl:summary")
        self.assertEqual((web["title"], web["state"], web["summary"]), ("Deployment shop/web", "behind", "Would change"))
        self.assertEqual(web["body"], {"format": "diff", "text": "--- live/apps.v1.Deployment.shop.web\n+++ planned/apps.v1.Deployment.shop.web\n"
                                                                 "@@ -6,7 +6,7 @@\n-  replicas: 2\n+  replicas: 4"})
        self.assertEqual((cm["title"], cm["summary"]), ("ConfigMap shop/web-config", "Would be made"))
        self.assertEqual((summary["state"], summary["facts"]["changes"]), ("behind", 2))
        self.assertEqual(r.outputs["KUBERNETES_PLAN_HASH"], summary["facts"]["planHash"])
        self.assertNotIn("super-secret", r.out + r.err + str(r.rows))
        self.assertFalse(any(c.split()[2:3] == ["apply"] for c in self.calls()), self.calls())
        # The same plan, though kubectl names other temporary files.
        self.assertEqual(self.go().row("kubectl:summary")["facts"]["planHash"], summary["facts"]["planHash"])

    def test_a_secret_changed_changes_the_plan(self):
        before = self.go().outputs["KUBERNETES_PLAN_HASH"]
        (self.dir / "k8s" / "secret.yaml").write_text("kind: Secret\nstringData: {password: another}\n")
        self.assertNotEqual(self.go().outputs["KUBERNETES_PLAN_HASH"], before)

    def test_applies_what_was_approved(self):
        plan = self.go().outputs["KUBERNETES_PLAN_HASH"]
        r = self.go("apply", RUNE_APPROVED_PLAN=f"other {plan}")
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual((r.row("kubectl:summary")["state"], r.row("kubectl:summary")["summary"]), ("ok", "2 applied"))
        applied = [c for c in self.calls() if " apply -f " in c]
        self.assertEqual(len(applied), 1, self.calls())
        self.assertTrue(applied[0].endswith("kubernetes-manifests.yaml"), applied)

    def test_refuses_what_was_not_approved(self):
        plan = self.go().outputs["KUBERNETES_PLAN_HASH"]
        r = self.go("apply", RUNE_APPROVED_PLAN=plan, SHIM_REPLICAS="9")
        self.assertEqual(r.code, 1)
        self.assertEqual(r.row("kubectl:summary")["state"], "bad")
        self.assertIn("not what was approved", r.row("kubectl:summary")["summary"])
        self.assertFalse(any(" apply -f " in c for c in self.calls()))

    def test_up_to_date(self):
        r = self.go("apply", SHIM_SAME="1")
        self.assertEqual((r.code, [x["id"] for x in r.rows]), (0, ["kubectl:summary"]))
        self.assertEqual(r.rows[0]["summary"], "up to date")
        self.assertFalse(any(" apply -f " in c for c in self.calls()))

    def test_kubectl_fails(self):
        r = self.go(SHIM_DIFF_EXIT="2")
        self.assertEqual(r.code, 1)
        self.assertIn("exit code 2", r.err)


class Helm(TestCase):
    def go(self, mode="plan", **env):
        log = Path(tempfile.mkdtemp(), "log")
        e = {**self.shims(helm=HELM), "PYTHONPATH": os.pathsep.join([str(HERE), LIB]), "SHIM_LOG": str(log), **env}
        r = run("kubernetes/helm", {"release": "shop", "chart": "./chart", "namespace": "shop", "values": "prod.yaml", "mode": mode}, env=e)
        return r, log.read_text().splitlines()

    def test_plan(self):
        r, calls = self.go()
        self.assertEqual(r.code, 0, r.err)
        web, secret = r.row("helm:shop/Deployment/web"), r.row("helm:shop/Secret/web-db")
        self.assertEqual((web["title"], web["summary"]), ("Deployment shop/web", "Would change"))
        self.assertEqual(web["body"]["text"], "  # Source: shop/templates/deployment.yaml\n-   replicas: 2\n+   replicas: 4")
        self.assertEqual(secret["summary"], "Would be made")
        self.assertNotIn("c3VwZXItc2VjcmV0", r.out + r.err + str(r.rows))
        self.assertIn("diff upgrade shop ./chart --namespace shop --values prod.yaml --allow-unreleased --detailed-exitcode --no-color", calls)
        self.assertFalse(any(c.startswith("upgrade") for c in calls))

    def test_applies_what_was_approved(self):
        plan = self.go()[0].outputs["KUBERNETES_PLAN_HASH"]
        r, calls = self.go("apply", RUNE_APPROVED_PLAN=plan)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn("upgrade --install shop ./chart --namespace shop --values prod.yaml", calls)

    def test_refuses_what_was_not_approved(self):
        r, calls = self.go("apply", RUNE_APPROVED_PLAN="0" * 64)
        self.assertEqual(r.code, 1)
        self.assertFalse(any(c.startswith("upgrade") for c in calls))


if __name__ == "__main__":
    unittest.main()
