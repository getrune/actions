import contextlib, io, sys, unittest

from helpers import ROOT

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
