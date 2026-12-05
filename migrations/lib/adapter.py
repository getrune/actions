import hashlib, json, os, shlex, subprocess, sys, tempfile

# ── What every migrations adapter shares: how it reads its inputs, runs the
# framework's own commands, and says what it found. ────────────────────────────


def inp(name, default=""):
    return os.environ.get("INPUT_" + name.upper(), "").strip() or default


HERE = os.path.abspath(inp("path", "."))
WORK = os.environ.get("RUNE_WORK") or tempfile.gettempdir()


def say(row):
    with open(os.environ.get("RUNE_REPORT") or os.devnull, "a") as f:
        f.write(json.dumps(row) + "\n")


def output(name, value):
    with open(os.environ.get("RUNE_OUTPUT") or os.devnull, "a") as f:
        f.write(f"{name}={value}\n")


SHOWN = {}


def hide(secret, shown="••••••"):
    """Prints shown wherever secret would be printed. Rune hides a secret
    variable's value, but not what an adapter makes from it, such as a
    connection string with the password from a URL."""
    if secret:
        SHOWN[secret] = shown


def masked(text):
    for secret in sorted(SHOWN, key=len, reverse=True):
        text = text.replace(secret, SHOWN[secret])
    return text


def sh(cmd, ok=(0,), env=None):
    """Runs a command in the project, and stops if it ends in a way not in ok."""
    print("$ " + shlex.join(masked(a) for a in cmd), flush=True)
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, env={**os.environ, **(env or {})})
    if ok is not None and p.returncode not in ok:
        sys.stderr.write(masked(p.stdout + p.stderr))
        sys.exit(f"{cmd[0]} ended with exit code {p.returncode}")
    return p


def finish(fw, name, version, pending, drift, migrate):
    """pending: [(id, title, sql)], oldest first. drift: rows already said.
    Says each pending migration and a summary, whose planHash is what the
    pending SQL is, in order: what an approval of it is an approval of.
    With mode apply, it then runs migrate, the framework's own command that
    applies them, unless they are not what was approved. Rune sets
    RUNE_APPROVED_PLAN, and only on a run approved with plans in front of the
    people who approved it."""
    h = hashlib.sha256()
    for mid, title, sql in pending:
        h.update(f"{mid}\0{sql}\0".encode())
    plan = h.hexdigest()
    applied, refused = False, ""
    if inp("mode", "plan") == "apply" and pending:
        approved = os.environ.get("RUNE_APPROVED_PLAN")
        if approved is not None and plan not in approved.split():
            refused = "not applied: what is pending is not what was approved"
        else:
            sh(migrate)
            applied = True
    for mid, title, sql in pending:
        say({"id": f"{fw}:{mid}", "title": title, "group": "pending", "state": "ok" if applied else "behind",
             "summary": "Applied" if applied else "Not yet applied", "body": {"format": "sql", "text": sql}})
    states = [r["state"] for r in drift] + (["behind"] if pending and not applied else []) + (["bad"] if refused else [])
    worst = next((s for s in ("bad", "unknown", "behind") if s in states), "ok")
    bits = [f"{len(pending)} applied" if applied else f"{len(pending)} pending" if pending else "up to date"]
    if refused:
        bits.append(refused)
    if any(r["state"] == "bad" and r["group"] == "model-drift" for r in drift):
        bits.append("the model has changes without a migration")
    if any(r["state"] == "bad" and r["group"] == "schema-drift" for r in drift):
        bits.append("the database has changes its migrations did not make")
    say({"id": f"{fw}:summary", "title": name, "state": worst, "summary": ", ".join(bits),
         "facts": {"framework": fw, "version": version, "pending": 0 if applied else len(pending), "planHash": plan}})
    output("MIGRATION_PLAN_HASH", plan)
    print(f"{name}: {', '.join(bits)}. Plan {plan}")
    if refused:
        sys.exit(f"The plan is {plan}; what was approved is {os.environ['RUNE_APPROVED_PLAN']}. "
                 "Plan again and have that approved.")


def drift_row(fw, key, title, state, summary, body=None, fmt="text"):
    row = {"id": f"{fw}:model" + (f":{key}" if key else ""), "title": title, "group": "model-drift",
           "state": state, "summary": summary}
    if body:
        row["body"] = {"format": fmt, "text": body}
    say(row)
    return row


def schema_row(fw, key, title, state, summary, body=None, fmt="diff"):
    row = {"id": f"{fw}:schema" + (f":{key}" if key else ""), "title": title, "group": "schema-drift",
           "state": state, "summary": summary}
    if body:
        row["body"] = {"format": fmt, "text": body}
    say(row)
    return row


def compare(fw, expected, live):
    """Says, object by object, how the framework's description of the database
    differs from its description of a database that only the migrations the
    database has had were applied to: what was done to it some other way.
    expected and live are {object: text}."""
    import difflib

    def lines(text):
        return [] if text is None else (text.rstrip("\n") + "\n").splitlines(True)

    rows = []
    for key in sorted(set(expected) | set(live)):
        a, b = expected.get(key), live.get(key)
        if a == b:
            continue
        summary = ("In the database, but no migration made it" if a is None else
                   "Made by its migrations, but not in the database" if b is None else
                   "Not as its migrations made it")
        diff = list(difflib.unified_diff(lines(a), lines(b), "migrations", "database"))[2:]
        rows.append(schema_row(fw, key, key, "bad", summary, "".join(diff)))
    return rows or [schema_row(fw, "", "Database schema", "ok", "As the migrations it has had left it")]

