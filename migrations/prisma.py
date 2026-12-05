import os, re, shlex, sys, tempfile
from adapter import inp, HERE, WORK, sh, finish, drift_row, schema_row

# ── Prisma ─────────────────────────────────────────────────────────────────────

import shutil

prisma = shlex.split(inp("prisma", "npx --no-install prisma"))
schema_file, migrations = inp("schema", "prisma/schema.prisma"), inp("migrations", "prisma/migrations")

m = re.search(r"^prisma\s*:\s*(\d+)\.(\d+)\.(\d+)", sh(prisma + ["--version"]).stdout, re.M)
if not m:
    sys.exit("Could not tell which version of Prisma this is")
version, major = ".".join(m.groups()), int(m.group(1))
# Prisma 7 reads where the database and the shadow database are from its config.
on_schema = ["--schema", schema_file] if major < 7 else []

# Which migrations the database does not have. migrate status ends in 1 when
# there are any, and says which.
p = sh(prisma + ["migrate", "status"] + on_schema, ok=None)
pending = []
if p.returncode != 0:
    m = re.search(r"have not yet been applied:\n((?:[^\n]+\n)+)", p.stdout + "\n")
    if not m:
        sys.stderr.write(p.stdout + p.stderr)
        sys.exit("prisma migrate status could not tell which migrations are pending")
    for name in m.group(1).split():
        path = os.path.join(HERE, migrations, name, "migration.sql")
        with open(path) as f:
            pending.append((name, name, f.read().strip()))

# What a migration of the schema as it is now would run. --exit-code ends in 2
# when there is a difference. It needs a shadow database to replay the
# migrations in.
drift = []
if major >= 7:
    cmd = ["migrate", "diff", "--from-migrations", migrations, "--to-schema", schema_file, "--script", "--exit-code"]
elif os.environ.get("SHADOW_DATABASE_URL"):
    cmd = ["migrate", "diff", "--from-migrations", migrations, "--to-schema-datamodel", schema_file,
           "--shadow-database-url", os.environ["SHADOW_DATABASE_URL"], "--script", "--exit-code"]
else:
    cmd = None
    drift.append(drift_row("prisma", "", "Model changes", "unknown",
                           "Set SHADOW_DATABASE_URL to check the schema against the migrations"))
if cmd:
    p = sh(prisma + cmd, ok=None)
    if p.returncode == 2:
        stmts = [l for l in p.stdout.splitlines() if l and not l.startswith("--")]
        drift.append(drift_row("prisma", "", "Model changes without a migration", "bad",
                               f"{len(stmts)} statement(s) a new migration would run", p.stdout.strip(), "sql"))
    elif p.returncode != 0:
        why = (p.stderr.strip().splitlines() or ["prisma migrate diff failed"])[-1]
        drift.append(drift_row("prisma", "", "Model changes", "unknown", why, (p.stdout + p.stderr).strip()))

def schema():
    """What turns a database that only the migrations the database has had were
    applied to into the database as it is: what was done to it some other way.
    Prisma replays those migrations into the shadow database to tell."""
    have = tempfile.mkdtemp(dir=WORK)
    names = {mid for mid, _, _ in pending}
    for entry in os.listdir(os.path.join(HERE, migrations)):
        src = os.path.join(HERE, migrations, entry)
        if not os.path.isdir(src):
            shutil.copy(src, have)
        elif entry not in names:
            shutil.copytree(src, os.path.join(have, entry))
    if major >= 7:
        cmd = ["migrate", "diff", "--from-migrations", have, "--to-config-datasource", "--script", "--exit-code"]
    elif os.environ.get("SHADOW_DATABASE_URL"):
        cmd = ["migrate", "diff", "--from-migrations", have, "--to-schema-datasource", schema_file,
               "--shadow-database-url", os.environ["SHADOW_DATABASE_URL"], "--script", "--exit-code"]
    else:
        return [schema_row("prisma", "", "Database schema", "unknown",
                           "Set SHADOW_DATABASE_URL to check the database against its migrations")]
    p = sh(prisma + cmd, ok=None)
    shutil.rmtree(have, ignore_errors=True)
    if p.returncode == 0:
        return [schema_row("prisma", "", "Database schema", "ok", "As the migrations it has had left it")]
    if p.returncode != 2:
        why = (p.stderr.strip().splitlines() or ["prisma migrate diff failed"])[-1]
        return [schema_row("prisma", "", "Database schema", "unknown", why, (p.stdout + p.stderr).strip(), "text")]
    # Each step of the script starts with a comment saying what it is: they are
    # said table by table.
    steps = {}
    for step in re.split(r"(?m)^(?=-- )", p.stdout):
        if step.strip():
            m = (re.search(r'\b(?:TABLE|ON)\s+(?:IF (?:NOT )?EXISTS\s+)?(?:"[^"]+"\.)?"([^"]+)"', step)
                 or re.search(r'"([^"]+)"(?!\.)', step))
            steps.setdefault(m.group(1) if m else "(database)", []).append(step.strip())
    return [schema_row("prisma", key, key, "bad",
                       "; ".join(l[3:] for s in done for l in s.splitlines() if l.startswith("-- ")) or "Changed outside its migrations",
                       "\n\n".join(done), "sql")
            for key, done in sorted(steps.items())]


if inp("mode", "plan") == "plan":
    drift += schema()

finish("prisma", "Prisma", version, pending, drift, prisma + ["migrate", "deploy"] + on_schema)
