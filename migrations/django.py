import json, os, re, shlex
from adapter import inp, WORK, sh, finish, drift_row, schema_row, compare

# ── Django ─────────────────────────────────────────────────────────────────────

manage = shlex.split(inp("python", "python3")) + ["manage.py"]
extra = ["--settings", inp("settings")] if inp("settings") else []
db = ["--database", inp("database", "default")]

version = sh(manage + ["version"] + extra).stdout.strip()

# Which migrations the database has: [X] applied, [ ] not, [-] a squashed one
# only partly.
pending, applied = [], {}
for line in sh(manage + ["showmigrations", "--plan"] + db + extra).stdout.splitlines():
    m = re.match(r"\[([ X-])\]\s+([\w.]+)\.(\w+)", line.strip())
    if m and m.group(1) == "X":
        applied[m.group(2)] = m.group(3)
    elif m:
        app, name = m.group(2), m.group(3)
        sql = sh(manage + ["sqlmigrate", app, name] + db + extra).stdout.strip()
        pending.append((f"{app}.{name}", f"{app}.{name}", sql))

# What makemigrations would write, app by app. --check ends in 1 when it would.
drift = []
p = sh(manage + ["makemigrations", "--check", "--dry-run", "-v", "3"] + extra, ok=None)
if p.returncode == 0:
    pass
elif p.returncode == 1 and "Migrations for '" in p.stdout:
    for part in re.split(r"(?m)^(?=Migrations for ')", p.stdout):
        m = re.match(r"Migrations for '([^']+)':", part)
        if m:
            ops = [l.strip()[2:] for l in part.splitlines() if l.strip().startswith(("+ ", "- ", "~ "))]
            drift.append(drift_row("django", m.group(1), f"{m.group(1)}: model changes without a migration", "bad",
                                   "; ".join(ops) or "makemigrations would write a migration", part.strip()))
else:
    drift.append(drift_row("django", "", "Model changes", "unknown", "makemigrations could not check",
                           (p.stdout + p.stderr).strip()))

# Django has no command that compares a database with its migrations, so it is
# asked to describe two: the database, and the shadow database once it is made
# again with only the migrations the database has had. This runs in the
# project, through manage.py shell, so that it is the project's own Django and
# settings; the shadow database is the database's settings with
# SHADOW_DATABASE_URL's name, user, password, host and port.
DESCRIBE = r'''
import copy, io, json, os
from urllib.parse import unquote, urlparse
from django.core.management import call_command
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

alias, targets = os.environ["RUNE_DATABASE"], json.loads(os.environ["RUNE_TARGETS"])
live = connections.settings[alias]
u = urlparse(os.environ["SHADOW_DATABASE_URL"])
shadow = copy.deepcopy(live)
shadow.update(NAME=unquote(u.path.lstrip("/")), USER=unquote(u.username or ""), PASSWORD=unquote(u.password or ""),
              HOST=u.hostname or "", PORT=str(u.port or ""))
if (shadow["HOST"], str(shadow["PORT"]), shadow["NAME"]) == (live["HOST"], str(live["PORT"]), live["NAME"]):
    raise SystemExit("SHADOW_DATABASE_URL is the database being checked")
connections.settings["rune_shadow"] = shadow
c = connections["rune_shadow"]
with c.schema_editor() as editor:
    for table in c.introspection.table_names():
        editor.execute(editor.sql_delete_table % {"table": editor.quote_name(table)})
for app, name in targets:
    call_command("migrate", app, name, database="rune_shadow", verbosity=0, interactive=False)


def describe(a):
    """inspectdb's model of each table, and the table's indexes and constraints,
    which inspectdb leaves out. Django's record of applied migrations is left out."""
    out, conn, tables = io.StringIO(), connections[a], {}
    call_command("inspectdb", database=a, stdout=out)
    for block in out.getvalue().split("\n\n\nclass ")[1:]:
        block = "class " + block.strip()
        table = block.split("db_table = '", 1)[1].split("'", 1)[0]
        if table == MigrationRecorder.Migration._meta.db_table:
            continue
        with conn.cursor() as cursor:
            constraints = conn.introspection.get_constraints(cursor, table)
        lines = []
        for n, k in sorted(constraints.items()):
            kind = ("primary key" if k["primary_key"] else "unique" if k["unique"] else "foreign key" if k["foreign_key"]
                    else "check" if k["check"] else "index" if k["index"] else "constraint")
            to = f" -> {'.'.join(k['foreign_key'])}" if k["foreign_key"] else ""
            lines.append(f"# {kind} {n} ({', '.join(k['columns'] or [])}){to}")
        tables[table] = block + ("\n\n" + "\n".join(lines) if lines else "")
    return tables


print("RUNE:" + json.dumps({"database": describe(alias), "migrations": describe("rune_shadow")}))
'''


def schema():
    if not os.environ.get("SHADOW_DATABASE_URL"):
        return [schema_row("django", "", "Database schema", "unknown",
                           "Set SHADOW_DATABASE_URL to a database whose tables can be dropped, to check the database against its migrations")]
    script = os.path.join(WORK, "rune-django-describe.py")
    with open(script, "w") as f:
        f.write(DESCRIBE)
    p = sh(manage + ["shell", "-c", f"exec(open({script!r}).read())"] + extra, ok=None,
           env={"RUNE_DATABASE": inp("database", "default"), "RUNE_TARGETS": json.dumps(list(applied.items()))})
    os.remove(script)
    if p.returncode != 0 or "RUNE:" not in p.stdout:
        why = ((p.stderr or p.stdout).strip().splitlines() or ["manage.py shell failed"])[-1]
        return [schema_row("django", "", "Database schema", "unknown", why, (p.stdout + p.stderr).strip(), "text")]
    seen = json.loads(p.stdout.split("RUNE:", 1)[1])
    return compare("django", seen["migrations"], seen["database"])


if inp("mode", "plan") == "plan":
    drift += schema()

finish("django", "Django", version, pending, drift, manage + ["migrate", "--noinput"] + db + extra)
