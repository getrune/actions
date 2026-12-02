ACTION = {
    "description": "When TLS certificates expire, and whether they are trusted for their name. Each host is a row: behind when it expires soon, bad when very soon, expired or not trusted",
    "inputs": [
        {"name": "hosts", "label": "Hosts", "required": True, "help": "One or more host or host:port (443 when not given), separated by spaces or commas"},
        {"name": "warnDays", "label": "Behind within (days)", "type": "number", "default": "30"},
        {"name": "badDays", "label": "Bad within (days)", "type": "number", "default": "7"},
        {"name": "timeout", "label": "Timeout (s)", "type": "number", "default": "10"},
        {"name": "fail", "label": "Fail the run when one is bad", "type": "boolean", "default": "false"},
    ],
}

from rune import items, number, row, finish, fail
import socket, ssl, time
from datetime import datetime, timezone


def split(target):
    host, _, port = target.rpartition(":") if target.count(":") == 1 else (target, "", "")
    return (host, int(port)) if port.isdigit() else (target, 443)


def name_of(parts):
    return ", ".join(v for rdn in parts or () for k, v in rdn if k == "commonName")


def check(target, warn, bad, timeout):
    host, port = split(target)
    facts = {"host": host, "port": port}
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
    except ssl.SSLCertVerificationError as e:
        return row(target, "bad", f"not trusted: {e.verify_message}", title=target, facts=facts)
    except Exception as e:
        return row(target, "bad", f"no TLS answer: {e}", title=target, facts=facts)
    ends = ssl.cert_time_to_seconds(cert["notAfter"])
    days = int((ends - time.time()) // 86400)
    facts.update(expires=datetime.fromtimestamp(ends, timezone.utc).strftime("%Y-%m-%d"), days=days,
                 subject=name_of(cert.get("subject")), issuer=name_of(cert.get("issuer")))
    summary = f"expires in {days} days" if days >= 0 else f"expired {-days} days ago"
    state = "bad" if days < bad else "behind" if days < warn else "ok"
    return row(target, state, summary, title=target, facts=facts)


hosts = items("hosts")
if not hosts:
    fail("hosts is required")
warn, bad, timeout = number("warnDays", 30), number("badDays", 7), number("timeout", 10)
finish([check(h, warn, bad, timeout) for h in hosts])
