"""What Rune's agent gives every command as `rune`, for running the actions here without it.

Rune's own has the same API: inp, items, number, flag, row, output, secret,
fail, finish. The tests put this folder on PYTHONPATH as the agent puts its
own.
"""
import json, os, re, sys

STATES = ("ok", "busy", "behind", "unknown", "bad")


def inp(name, default=""):
    """An input, as Rune gives it: INPUT_ and its name in capitals."""
    return os.environ.get("INPUT_" + name.upper(), "").strip() or default


def items(name):
    """An input that lists things, separated by commas, spaces or new lines."""
    return [x for x in re.split(r"[\s,]+", inp(name)) if x]


def number(name, default):
    v = inp(name, str(default))
    try:
        return float(v)
    except ValueError:
        fail(f"{name} must be a number, not {v!r}")


def flag(name, default=False):
    v = inp(name, "true" if default else "false").lower()
    return v in ("true", "yes", "1", "on")


def row(id, state, summary="", *, title=None, group=None, detail=None, url=None, facts=None, body=None, fmt="text"):
    """Says what one thing was found to be: a line of JSON in $RUNE_REPORT."""
    assert state in STATES, state
    r = {"id": id, "state": state}
    for k, v in (("title", title), ("group", group), ("summary", summary), ("detail", detail), ("url", url)):
        if v:
            r[k] = v
    if facts:
        r["facts"] = {k: v for k, v in facts.items() if v is not None}
    if body:
        r["body"] = {"format": fmt, "text": body}
    with open(os.environ.get("RUNE_REPORT") or os.devnull, "a") as f:
        f.write(json.dumps(r) + "\n")
    print(f"[{state}] {title or id}" + (f": {summary}" if summary else ""))
    return state


def output(name, value):
    """An output later commands get as $NAME."""
    with open(os.environ.get("RUNE_OUTPUT") or os.devnull, "a") as f:
        f.write(f"{name}={value}\n")


def secret(name, value):
    """An output later commands get as $NAME, hidden wherever it would be shown."""
    with open(os.environ.get("RUNE_SECRET_OUTPUT") or os.devnull, "a") as f:
        f.write(f"{name}={value}\n")


def fail(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def finish(states):
    """Ends the run: failed if anything was bad and the input fail says so."""
    if flag("fail") and "bad" in states:
        fail(f"{states.count('bad')} of {len(states)} checks are bad")
