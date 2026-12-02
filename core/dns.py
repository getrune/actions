from rune import inp, items, row, finish, fail
import socket

FAMILY = {"any": socket.AF_UNSPEC, "A": socket.AF_INET, "AAAA": socket.AF_INET6}


def check(name, family, expect):
    try:
        found = sorted({a[4][0] for a in socket.getaddrinfo(name, None, family, socket.SOCK_STREAM)})
    except socket.gaierror as e:
        return row(name, "bad", f"does not resolve: {e.strerror}", title=name)
    facts = {"addresses": " ".join(found)}
    missing = [a for a in expect if a not in found]
    if missing:
        return row(name, "bad", f"not {', '.join(missing)}", title=name, facts=facts)
    return row(name, "ok", ", ".join(found), title=name, facts=facts)


names = items("names")
if not names:
    fail("names is required")
family, expect = FAMILY[inp("type", "any")], items("expect")
finish([check(n, family, expect) for n in names])
