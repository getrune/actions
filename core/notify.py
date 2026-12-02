from rune import inp, fail
import json, os, urllib.error, urllib.parse, urllib.request

message, variable, fmt = inp("message"), inp("variable", "WEBHOOK_URL"), inp("format", "slack")
if not message:
    fail("message is required")
url = os.environ.get(variable, "").strip()
if not url:
    fail(f"the variable {variable} is not set")
host = urllib.parse.urlsplit(url).hostname or "?"  # said instead of the address, which is a secret
if not url.startswith("https://"):
    fail(f"the webhook in {variable} must be an https:// address")
body = {"slack": {"text": message}, "mattermost": {"text": message}, "discord": {"content": message},
        "json": {"message": message, "run": os.environ.get("RUNE_RUN_ID", "")}}[fmt]
req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                             headers={"Content-Type": "application/json", "User-Agent": "rune-actions"})
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        print(f"Posted to {host}: {r.status}")
except urllib.error.HTTPError as e:
    fail(f"{host} refused it: {e.code} {e.read(500).decode('utf-8', 'replace')}")
except Exception as e:
    fail(f"could not reach {host}: {getattr(e, 'reason', e)}")
