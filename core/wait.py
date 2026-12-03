from rune import inp, items, number, row, fail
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


targets = list(dict.fromkeys(items("target")))
if not targets:
    # Given by an earlier command, which found nothing to wait for.
    print("Nothing to wait for")
    raise SystemExit(0)
allowed, limit, every = inp("status", "2xx"), number("timeout", 300), max(number("interval", 5), 1)
start, tries, why = time.monotonic(), {t: 0 for t in targets}, {}
waiting = list(targets)
while True:
    for target in list(waiting):
        tries[target] += 1
        why[target] = once(target, allowed, min(every, 10))
        if why[target] is None:
            waited = round(time.monotonic() - start)
            row(target, "ok", f"answered after {waited} s", title=target, facts={"seconds": waited, "tries": tries[target]})
            waiting.remove(target)
    waited = round(time.monotonic() - start)
    if not waiting:
        break
    if waited >= limit:
        for target in waiting:
            row(target, "bad", f"no answer in {waited} s: {why[target]}", title=target, facts={"seconds": waited, "tries": tries[target]})
        fail(f"{', '.join(waiting)} did not answer in {limit:g} s: {why[waiting[0]]}" if len(waiting) == 1 else
             f"{len(waiting)} of {len(targets)} did not answer in {limit:g} s: " + "; ".join(f"{t}: {why[t]}" for t in waiting))
    print(f"not yet: {'; '.join(f'{t} ({why[t]})' for t in waiting)}; trying again in {every:g} s", flush=True)
    time.sleep(every)
