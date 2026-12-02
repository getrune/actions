ACTION = {
    "description": "What names resolve to, from this worker. Each name is a row: bad when it does not resolve, or not to the addresses expected",
    "inputs": [
        {"name": "names", "label": "Names", "required": True, "help": "One or more host names, separated by spaces or commas"},
        {"name": "type", "label": "Addresses", "type": "select", "options": ["any", "A", "AAAA"], "default": "any", "help": "IPv4 (A), IPv6 (AAAA) or both"},
        {"name": "expect", "label": "Expected", "help": "Addresses each name must resolve to, separated by spaces or commas. Empty: any"},
        {"name": "fail", "label": "Fail the run when one is bad", "type": "boolean", "default": "false"},
    ],
}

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
