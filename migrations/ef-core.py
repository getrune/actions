import json, os, re, subprocess, sys, tempfile
from adapter import inp, HERE, WORK, sh, hide, finish, drift_row, schema_row, compare

# ── EF Core ────────────────────────────────────────────────────────────────────

import glob, shutil
from urllib.parse import parse_qs, unquote, urlparse


def connection(variable):
    """The connection string in variable, or None. A postgres:// URL is written
    as Npgsql takes it, and its password is not printed."""
    cs = os.environ.get(variable, "").strip()
    if not re.match(r"postgres(ql)?://", cs):
        return cs or None
    u = urlparse(cs)
    parts = {"Host": u.hostname, "Port": u.port or 5432, "Database": unquote(u.path.lstrip("/")),
             "Username": unquote(u.username or ""), "Password": unquote(u.password or "")}
    if "sslmode" in parse_qs(u.query):
        parts["SSL Mode"] = parse_qs(u.query)["sslmode"][0].replace("-", "").title()
    cs = ";".join(f"{k}={v}" for k, v in parts.items() if v)
    if parts["Password"]:
        hide(cs, ";".join(f"{k}={'••••••' if k == 'Password' else v}" for k, v in parts.items() if v))
    return cs


def data(p):
    """What dotnet ef said as data, its other lines left out."""
    return json.loads("\n".join(l[5:] for l in p.stdout.splitlines() if l.startswith("data:")))


dotnet = ["dotnet"]
if inp("dockerfile"):
    # dotnet runs in a container of the project's own image, which has the
    # .NET SDK and dotnet-ef, so the worker needs Docker and not .NET. The
    # run's folder is at the same path in it, so the paths here are its paths
    # too, and it is on the worker's network, so it reaches the database as
    # the worker would. It runs as the image's user: what it leaves is given
    # to the worker's user when this ends.
    import atexit, signal
    shutil.which("docker") or sys.exit("This machine does not have docker, which a dockerfile needs")
    WORK = os.environ.get("RUNE_WORK") or tempfile.mkdtemp()
    shared = [WORK] + ([os.getcwd()] if not os.getcwd().startswith(WORK + os.sep) else [])
    build, cached = ["docker", "build", "-f", os.path.abspath(inp("dockerfile"))], False
    if inp("dockerTarget"):
        build += ["--target", inp("dockerTarget")]
    if inp("dockerCache"):
        # Without containerd's store, Docker's own builder cannot save a cache.
        if "io.containerd.snapshotter" in sh(["docker", "info", "-f", "{{.DriverStatus}}"], ok=None).stdout:
            cache = f"type=registry,ref={inp('dockerCache')}"
            build += ["--cache-from", cache, "--cache-to", cache + ",mode=max,image-manifest=true,oci-mediatypes=true,ignore-error=true"]
            cached = True
        else:
            print("Building without the cache: this Docker does not keep its images in containerd's store", flush=True)
    print(f"Building {inp('dockerfile')}" + (f", stage {inp('dockerTarget')}" if inp("dockerTarget") else ""), flush=True)
    context = os.path.abspath(inp("dockerContext", "."))
    if cached:
        # Not -q, as what it prints says which steps the cache had: "#7 [build 2/9] RUN …", then "#7 CACHED".
        iid = os.path.join(WORK, f"rune-ef-{os.getpid()}.iid")
        said = sh(build + ["--progress", "plain", "--iidfile", iid, context]).stderr
        with open(iid) as f:
            image = f.read().strip()
        steps = set(re.findall(r"^#(\d+) \[[^\]]*\d+/\d+\] (?!FROM )", said, re.M))
        had = steps & set(re.findall(r"^#(\d+) CACHED", said, re.M))
        print(f"{len(had)} of {len(steps)} build steps came from the cache", flush=True)
    else:
        image = sh(build + ["-q", context]).stdout.strip().splitlines()[-1]
    box = f"rune-ef-{os.environ.get('RUNE_RUN_ID') or os.getpid()}"

    def done():
        subprocess.run(["docker", "exec", box, "chown", "-R", f"{os.getuid()}:{os.getgid()}"] + shared, capture_output=True)
        subprocess.run(["docker", "rm", "-f", box], capture_output=True)

    atexit.register(done)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    sh(["docker", "run", "-d", "--rm", "--name", box, "--network", "host", "--entrypoint", "sleep",
        "-e", "DOTNET_CLI_TELEMETRY_OPTOUT=1", "-e", "DOTNET_NOLOGO=1"]
       + [a for d in shared for a in ("-v", f"{d}:{d}")] + [image, "3600"])
    dotnet = ["docker", "exec", "-w", HERE, box, "dotnet"]
elif not shutil.which("dotnet"):
    sys.exit("This machine does not have dotnet, which migrations/ef-core needs unless it is given a dockerfile")
# A global dotnet-ef finds .NET only in the usual places or in DOTNET_ROOT,
# so one installed in a home folder (~/.dotnet) needs DOTNET_ROOT, which an
# agent run as a service has not been given: it is where dotnet is.
elif not os.environ.get("DOTNET_ROOT"):
    root = os.path.dirname(os.path.realpath(shutil.which("dotnet")))
    if os.path.isdir(os.path.join(root, "host", "fxr")):
        os.environ["DOTNET_ROOT"] = root

ef = dotnet + ["ef"]
on = ["--prefix-output"]
for flag, name in (("--project", "project"), ("--startup-project", "startupProject"), ("--context", "context")):
    if inp(name):
        on += [flag, inp(name)]
cs = connection(inp("connectionVariable", "DATABASE_URL"))

# A local dotnet-ef is the one the project chose; restoring it does nothing
# when there is no manifest.
sh(dotnet + ["tool", "restore"], ok=None)
version = sh(ef + ["--version"]).stdout.strip().splitlines()[-1]

# The first command builds the project; the rest use what it built.
listed = data(sh(ef + ["migrations", "list", "--json"] + on + (["--connection", cs] if cs else [])))
if any(m.get("applied") is None for m in listed):
    sys.exit("dotnet ef could not tell which migrations the database has: is it reachable?")
pending, prev = [], "0"
for m in listed:
    if not m["applied"]:
        out = os.path.join(WORK, f"rune-ef-{os.getpid()}.sql")
        sh(ef + ["migrations", "script", prev, m["id"], "--no-build", "-o", out] + on)
        with open(out, encoding="utf-8-sig") as f:
            pending.append((m["id"], m["name"], f.read().strip()))
        os.remove(out)
    prev = m["id"]


def probe():
    """The Up of the migration EF would add now, or "". Adding one rewrites the
    model snapshot in the project, so the snapshots are put back as they were."""
    snaps = {p: open(p, "rb").read() for p in glob.glob(os.path.join(HERE, "**", "*ModelSnapshot.cs"), recursive=True)
             if "/obj/" not in p and "/bin/" not in p}
    out = tempfile.mkdtemp(dir=WORK)
    try:
        made = data(sh(ef + ["migrations", "add", "RunePendingModelChanges", "--no-build", "--json", "-o", out] + on))
        if made.get("snapshotFile") and made["snapshotFile"] not in snaps:
            os.remove(made["snapshotFile"])
        code = open(made["migrationFile"]).read()
    finally:
        for p, b in snaps.items():
            open(p, "wb").write(b)
        shutil.rmtree(out, ignore_errors=True)
    m = re.search(r"void Up\(MigrationBuilder migrationBuilder\)\s*\{(.*?)\n        \}\n", code, re.S)
    lines = (m.group(1) if m else "").splitlines()
    return "\n".join(l[12:] if l.startswith(" " * 12) else l for l in lines).strip()


# has-pending-model-changes (EF 8 and later) ends in 1 when there are changes;
# what they are is the migration that adding one would write.
drift = []
p = sh(ef + ["migrations", "has-pending-model-changes", "--no-build"] + on, ok=None)
if p.returncode != 0 and "Changes have been made to the model" not in p.stdout + p.stderr and "has-pending-model-changes" not in p.stderr:
    drift.append(drift_row("ef", "", "Model changes", "unknown", "dotnet ef could not check", (p.stdout + p.stderr).strip()))
elif p.returncode != 0:
    up = probe()
    if up:
        ops = []
        for op, args in re.findall(r"migrationBuilder\.(\w+)(?:<[^>]*>)?\((.*?)\);", up, re.S):
            name, table = re.search(r'\bname:\s*"([^"]+)"', args), re.search(r'\btable:\s*"([^"]+)"', args)
            ops.append(" ".join([op] + ([name.group(1)] if name else []) + ([f"on {table.group(1)}"] if table else [])))
        summary = "; ".join(ops) or "A new migration would change the database"
        drift.append(drift_row("ef", "", "Model changes without a migration", "bad", summary, up))



def database(c):
    kv = {}
    for part in (c or "").split(";"):
        k, _, v = part.partition("=")
        kv[k.strip().lower()] = v.strip()
    return (kv.get("database") or kv.get("initial catalog") or "").lower()


def described(folder):
    """What EF scaffolded into folder, entity by entity: each class, and how
    the context configures it. What else the context configures is
    "(database)"."""
    context = open(os.path.join(folder, "RuneSchema.cs")).read()
    config = dict(re.findall(r"modelBuilder\.Entity<(\w+)>\(entity =>\s*\{\n(.*?)\n        \}\);\n", context, re.S))
    objects = {}
    for path in sorted(glob.glob(os.path.join(folder, "*.cs"))):
        name = os.path.basename(path)[:-3]
        if name != "RuneSchema":
            code = open(path).read()
            code = code[code.find("public partial class"):].strip()
            lines = config.pop(name, "").splitlines()
            objects[name] = code + ("\n\n// OnModelCreating\n" + "\n".join(l[12:] for l in lines) if lines else "")
    rest = re.sub(r"\s*modelBuilder\.Entity<\w+>\(entity =>.*?\n        \}\);\n", "\n", context, flags=re.S)
    rest = re.sub(r"\n\s*public virtual DbSet<.*", "", rest)
    objects["(database)"] = "\n".join(l for l in rest[rest.find("public partial class"):].splitlines() if l.strip())
    return objects


def schema():
    """EF has no command that compares a database with its migrations, so it
    is asked to describe two: the database, by scaffolding a model from it,
    and the shadow database, once EF has moved it to the last migration the
    database has had."""
    shadow = connection("SHADOW_DATABASE_URL")
    if not shadow:
        return [schema_row("ef", "", "Database schema", "unknown",
                           "Set SHADOW_DATABASE_URL to a database only this uses, to check the database against its migrations")]
    if not cs:
        return [schema_row("ef", "", "Database schema", "unknown",
                           "Set the connection variable, to check the database against its migrations")]
    if not database(shadow) or database(shadow) == database(cs):
        return [schema_row("ef", "", "Database schema", "unknown",
                           "SHADOW_DATABASE_URL must name a database other than the one checked")]
    provider = data(sh(ef + ["dbcontext", "info", "--json", "--no-build"] + on))["providerName"]
    applied = [m["id"] for m in listed if m["applied"]]
    # update moves a database to a migration from wherever it is, back or on.
    sh(ef + ["database", "update", applied[-1] if applied else "0", "--no-build", "--connection", shadow] + on)
    # scaffold's --context is the name of the context it writes.
    projects = [a for i, a in enumerate(on) if a in ("--project", "--startup-project") or (i and on[i - 1] in ("--project", "--startup-project"))]
    seen = {}
    for side, c in (("database", cs), ("migrations", shadow)):
        out = os.path.join(WORK, f"rune-ef-{side}")
        shutil.rmtree(out, ignore_errors=True)
        sh(ef + ["dbcontext", "scaffold", c, provider, "-o", out, "--context", "RuneSchema", "--namespace", "RuneSchema",
                 "--context-namespace", "RuneSchema", "--no-onconfiguring", "--force", "--no-build", "--prefix-output"] + projects)
        seen[side] = described(out)
        shutil.rmtree(out, ignore_errors=True)
    return compare("ef", seen["migrations"], seen["database"])


if inp("mode", "plan") == "plan":
    drift += schema()

update = ["database", "update", pending[-1][0] if pending else "", "--no-build"] + (["--connection", cs] if cs else [])
finish("ef", "EF Core" + (f" ({inp('context')})" if inp("context") else ""), version, pending, drift, ef + update + on)
