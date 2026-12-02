ACTION = {
    "description": "Waits until an address answers, such as a service just deployed, and fails if it does not in time. An http(s) address must answer with a fine status; host:port must accept a connection",
    "inputs": [
        {"name": "target", "label": "Address", "required": True, "help": "An http:// or https:// address, or host:port"},
        {"name": "status", "label": "Status", "default": "2xx", "help": "For an address: the statuses that are fine, such as 200, 2xx or 200,301"},
        {"name": "timeout", "label": "Give up after (s)", "type": "number", "default": "300"},
        {"name": "interval", "label": "Try every (s)", "type": "number", "default": "5"},
    ],
}

from rune import inp, number, row, fail
import socket, ssl, time, urllib.error, urllib.request


def fine(code, allowed):
    for a in allowed.replace(" ", "").split(","):
        if a == str(code) or (len(a) == 3 and a.endswith("xx") and a[0] == str(code)[0]):
            return True
    return False


def once(target, allowed, timeout):
    """None when it answered as it should; otherwise why not."""
    if target.startswith(("http://", "https://")):
        try:
            req = urllib.request.Request(target, headers={"User-Agent": "rune-actions"})
            with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:
            return str(getattr(e, "reason", e))
        return None if fine(code, allowed) else f"status {code}"
    host, _, port = target.rpartition(":")
    if not host or not port.isdigit():
        fail(f"{target} is neither an http(s) address nor host:port")
    try:
        socket.create_connection((host.strip("[]"), int(port)), timeout=timeout).close()
    except Exception as e:
        return str(e)
    return None


target = inp("target")
if not target:
    fail("target is required")
allowed, limit, every = inp("status", "2xx"), number("timeout", 300), max(number("interval", 5), 1)
start = time.monotonic()
tries = 0
while True:
    tries += 1
    why = once(target, allowed, min(every, 10))
    waited = round(time.monotonic() - start)
    if why is None:
        row(target, "ok", f"answered after {waited} s", title=target, facts={"seconds": waited, "tries": tries})
        break
    if waited >= limit:
        row(target, "bad", f"no answer in {waited} s: {why}", title=target, facts={"seconds": waited, "tries": tries})
        fail(f"{target} did not answer in {limit:g} s: {why}")
    print(f"not yet ({why}); trying again in {every:g} s", flush=True)
    time.sleep(every)
