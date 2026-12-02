from rune import items, number, row, finish, fail
import socket, time


def check(target, timeout):
    host, _, port = target.rpartition(":")
    if not host or not port.isdigit():
        fail(f"{target} is not host:port")
    start = time.monotonic()
    try:
        socket.create_connection((host.strip("[]"), int(port)), timeout=timeout).close()
    except Exception as e:
        return row(target, "bad", f"no connection: {e}", title=target)
    ms = round((time.monotonic() - start) * 1000)
    return row(target, "ok", f"connected in {ms} ms", title=target, facts={"ms": ms})


targets = items("targets")
if not targets:
    fail("targets is required")
timeout = number("timeout", 5)
finish([check(t, timeout) for t in targets])
