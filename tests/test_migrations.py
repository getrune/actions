import contextlib, io, sys, unittest

from helpers import ROOT, TestCase, run

sys.path.insert(0, str(ROOT / "migrations" / "lib"))
import adapter  # noqa: E402


class Hiding(unittest.TestCase):
    def test_a_hidden_value_is_not_printed(self):
        secret = "Host=db;Username=app;Password=it's s3cret"
        adapter.hide(secret, "Host=db;Username=app;Password=••••••")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            adapter.sh([sys.executable, "-c", "import sys; print(sys.argv[-1]); sys.exit(3)", "--connection", secret])
        said = out.getvalue() + err.getvalue()
        self.assertIn("--connection 'Host=db;Username=app;Password=••••••'", said)
        self.assertNotIn("s3cret", said)
        self.assertIn("Password=••••••", err.getvalue())  # what the command printed, shown when it failed


# Says how it was called, and stops the action at the build.
DOCKER = """
import os, sys
if sys.argv[1] == "info":
    print(os.environ["STORE"])
elif "--iidfile" in sys.argv and os.environ.get("SAID"):
    sys.stderr.write(os.environ["SAID"])
    open(sys.argv[sys.argv.index("--iidfile") + 1], "w").write("sha256:abc")
else:
    sys.exit(" ".join(sys.argv[1:]))
"""


class DockerCache(TestCase):
    def build(self, store, said="", **inputs):
        env = {**self.shims(docker=DOCKER), "STORE": store, "SAID": said}
        env["PYTHONPATH"] = str(ROOT / "migrations" / "lib")
        return run("migrations/ef-core", {"dockerfile": "Dockerfile", **inputs}, env=env)

    def test_the_build_reads_and_writes_the_cache(self):
        r = self.build("[[driver-type io.containerd.snapshotter.v1]]", dockerCache="reg/cache:ef")
        self.assertIn("--cache-from type=registry,ref=reg/cache:ef --cache-to type=registry,ref=reg/cache:ef,mode=max", r.err)

    def test_it_says_how_many_steps_the_cache_had(self):
        said = """#5 [build 1/4] FROM example.com/sdk:9.0
#5 CACHED
#6 [build 2/4] RUN restore
#6 CACHED
#7 [build 3/4] COPY . .
#7 DONE 0.1s
#8 [build 4/4] RUN compile
#8 0.5 #6 CACHED
#8 DONE 9.0s
"""
        r = self.build("[[driver-type io.containerd.snapshotter.v1]]", said, dockerCache="reg/cache:ef")
        self.assertIn("1 of 3 build steps came from the cache", r.out)
        self.assertIn("sha256:abc", r.err)  # what it runs is what it built

    def test_a_docker_that_cannot_save_one_builds_without(self):
        r = self.build("[[Backing Filesystem extfs]]", dockerCache="reg/cache:ef")
        self.assertIn(" -q ", r.err)
        self.assertNotIn("--cache", r.err)
        self.assertIn("Building without the cache", r.out)

    def test_without_the_input_there_is_none(self):
        self.assertNotIn("--cache", self.build("[[driver-type io.containerd.snapshotter.v1]]").err)
