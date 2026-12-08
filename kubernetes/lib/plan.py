"""What kubernetes/kubectl and kubernetes/helm share: how they run their tool,
and how they say what a plan would change and apply it only if that is what
was approved."""
import hashlib, os, shlex, subprocess, sys

from rune import fail, output, row


def run(cmd, ok=(0,), hint=""):
    """Runs a command, and stops if it ends in a way not in ok."""
    print("$ " + shlex.join(cmd), flush=True)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode not in ok:
        sys.stderr.write(p.stdout + p.stderr)
        fail(f"{cmd[0]} ended with exit code {p.returncode}" + (f". {hint}" if hint else ""))
    return p


SAID = {"changed": "Would change", "added": "Would be made", "removed": "Would be removed"}


def finish(tool, name, rendered, objects, apply, mode):
    """objects: [(key, title, status, diff)], status changed, added or removed.
    Says each object that would change, with its diff, and a summary whose
    planHash is a hash of what would be applied (rendered, never shown, so
    that a Secret whose data the diff hides still counts) and of what that
    changes. With mode apply, it then applies, unless that is not what was
    approved. Rune sets RUNE_APPROVED_PLAN, and only on a run approved with
    plans in front of the people who approved it."""
    h = hashlib.sha256(rendered.encode() + b"\0")
    for key, _, status, diff in objects:
        h.update(f"{key}\0{status}\0{diff}\0".encode())
    plan = h.hexdigest()
    applied, refused = False, ""
    if mode == "apply" and objects:
        approved = os.environ.get("RUNE_APPROVED_PLAN")
        if approved is not None and plan not in approved.split():
            refused = "not applied: what it would change is not what was approved"
        else:
            apply()
            applied = True
    for key, title, status, diff in objects:
        row(f"{tool}:{key}", "ok" if applied else "behind", "Applied" if applied else SAID[status],
            title=title, group="changes", body=diff, fmt="diff")
    bits = [f"{len(objects)} applied" if applied else f"{len(objects)} to change" if objects else "up to date"]
    if refused:
        bits.append(refused)
    state = "bad" if refused else "behind" if objects and not applied else "ok"
    row(f"{tool}:summary", state, ", ".join(bits), title=name,
        facts={"changes": 0 if applied else len(objects), "planHash": plan})
    output("KUBERNETES_PLAN_HASH", plan)
    if refused:
        fail(f"The plan is {plan}; what was approved is {os.environ['RUNE_APPROVED_PLAN']}. Plan again and have that approved.")
