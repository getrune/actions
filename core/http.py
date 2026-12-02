from rune import inp, items, number, row, finish, fail
import ssl, time, urllib.error, urllib.request


def fine(code, allowed):
    for a in allowed.replace(" ", "").split(","):
        if a == str(code) or (len(a) == 3 and a.endswith("xx") and a[0] == str(code)[0]):
            return True
    return False


def check(url, allowed, contains, max_ms, timeout):
    facts = {"url": url}
    start = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "rune-actions"})
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            code, text = r.status, r.read(1 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read(1 << 20).decode("utf-8", "replace")
    except Exception as e:  # unreachable, refused, TLS, timeout
        reason = getattr(e, "reason", e)
        return row(url, "bad", f"no answer: {reason}", title=url, url=url, facts=facts)
    ms = round((time.monotonic() - start) * 1000)
    facts.update(status=code, ms=ms)
    if not fine(code, allowed):
        return row(url, "bad", f"status {code}, not {allowed}", title=url, url=url, facts=facts)
    if contains and contains not in text:
        return row(url, "bad", f"status {code}, but without {contains!r}", title=url, url=url, facts=facts)
    if max_ms and ms > max_ms:
        return row(url, "bad", f"took {ms} ms, more than {max_ms:g}", title=url, url=url, facts=facts)
    return row(url, "ok", f"status {code} in {ms} ms", title=url, url=url, facts=facts)


urls = items("urls")
if not urls:
    fail("urls is required")
for u in urls:
    if not u.startswith(("http://", "https://")):
        fail(f"{u} is not an http:// or https:// address")
allowed, contains, max_ms, timeout = inp("status", "2xx"), inp("contains"), number("maxMs", 0), number("timeout", 10)
finish([check(u, allowed, contains, max_ms, timeout) for u in urls])
