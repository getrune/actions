from rune import inp, items, number, flag, row, finish, fail
import subprocess, time

SCOPE = ["--user"] if flag("user") else []


def show(unit):
    out = subprocess.run(["systemctl", *SCOPE, "show", unit, "--no-pager",
                          "--property=LoadState,ActiveState,SubState,UnitFileState,ActiveEnterTimestamp,Description"],
                         capture_output=True, text=True).stdout
    return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)


def report(unit, p):
    facts = {"state": f"{p.get('ActiveState', '?')} ({p.get('SubState', '?')})", "enabled": p.get("UnitFileState") or None,
             "since": p.get("ActiveEnterTimestamp") or None}
    if p.get("LoadState") == "not-found":
        return row(unit, "bad", "no such unit", title=unit)
    active = p.get("ActiveState")
    state = {"active": "ok", "reloading": "busy", "activating": "busy", "deactivating": "busy"}.get(active, "bad")
    return row(unit, state, f"{active} ({p.get('SubState')})", title=p.get("Description") or unit, facts=facts)


units = items("units")
if not units:
    fail("units is required")
if inp("action", "status") == "restart":
    for u in units:
        p = subprocess.run(["systemctl", *SCOPE, "restart", u], capture_output=True, text=True)
        if p.returncode:
            fail(f"systemctl restart {u}: {p.stderr.strip()}")
        print(f"Restarted {u}", flush=True)
    until = time.monotonic() + number("timeout", 60)
    while time.monotonic() < until and any(show(u).get("ActiveState") != "active" for u in units):
        time.sleep(1)
finish([report(u, show(u)) for u in units])
