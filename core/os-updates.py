from rune import row, finish, fail
import shutil, socket, subprocess


def run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode, p.stdout


def apt():
    _, out = run("apt-get", "-s", "-q", "upgrade")
    lines = [l for l in out.splitlines() if l.startswith("Inst ")]
    return [l.split()[1] for l in lines], [l.split()[1] for l in lines if "-security" in l]


def dnf(tool):
    code, out = run(tool, "-q", "check-update")
    if code not in (0, 100):
        fail(f"{tool} check-update failed")
    pkgs = [l.split()[0] for l in out.splitlines() if l and not l.startswith((" ", "Obsoleting", "Last metadata")) and len(l.split()) == 3]
    _, sec = run(tool, "-q", "updateinfo", "list", "--security")
    return pkgs, sorted({l.split()[-1] for l in sec.splitlines() if l.strip()})


def apk():
    _, out = run("apk", "version", "-l", "<")
    pkgs = [l.split()[0] for l in out.splitlines()[1:] if "<" in l]
    return pkgs, []  # apk does not say which are for security: each is counted as one


for name, ask in (("apt", apt), ("dnf", lambda: dnf("dnf")), ("yum", lambda: dnf("yum")), ("apk", apk)):
    if shutil.which("apt-get" if name == "apt" else name):
        break
else:
    fail("this worker has none of apt, dnf, yum or apk")

pkgs, security = ask()
host = socket.gethostname()
facts = {"manager": name, "pending": len(pkgs), "security": len(security) if name != "apk" else None}
if name == "apk" and pkgs:
    security = pkgs
state = "behind" if security else "ok"
summary = (f"{len(security)} security update{'s' * (len(security) != 1)} of {len(pkgs)}" if security and name != "apk"
           else f"{len(pkgs)} update{'s' * (len(pkgs) != 1)} waiting" if pkgs else "up to date")
body = "\n".join(sorted(pkgs)) if pkgs else None
finish([row(f"os-updates:{host}", state, summary, title=host, facts=facts, body=body)])
