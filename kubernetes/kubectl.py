import os, re, tempfile
from pathlib import Path

from rune import fail, flag, inp
from plan import finish, run

KUBECTL = ["kubectl"] + (["--context", inp("context")] if inp("context") else [])
NS = ["-n", inp("namespace")] if inp("namespace") else []
path = inp("path", "k8s")


def render():
    """The manifests as one file: what is diffed, hashed and applied alike."""
    if flag("kustomize"):
        return run(KUBECTL + ["kustomize", path]).stdout
    p = Path(path)
    if not p.exists():
        fail(f"there is no {path}")
    files = [p] if p.is_file() else sorted(f for f in p.rglob("*") if f.is_file() and f.suffix in (".yaml", ".yml", ".json"))
    if not files:
        fail(f"{path} has no .yaml, .yml or .json files")
    return "".join(f"---\n# {f}\n{f.read_text().rstrip()}\n" for f in files)


HEADER = re.compile(r"^diff -u -N (\S+) (\S+)$")


def objects(out):
    """kubectl diff's output, by object. It names each by the temporary files
    it compared, group.version.Kind.namespace.name, which change each time,
    so those lines are named live/ and planned/ instead."""
    found = []
    for line in out.splitlines():
        m = HEADER.match(line)
        if m:
            found.append([os.path.basename(m.group(2)), []])
        elif found:
            key, lines = found[-1]
            if line.startswith(("--- ", "+++ ")):
                line = line[:4] + ("live/" if line.startswith("-") else "planned/") + key
            lines.append(line)
    out = []
    for key, lines in found:
        parts = key.split(".")
        at = next((i for i, x in enumerate(parts) if x[:1].isupper()), 0)
        kind, rest = parts[at], parts[at + 1:]
        title = f"{kind} {rest[0]}/{'.'.join(rest[1:])}" if len(rest) > 1 else f"{kind} {'.'.join(rest)}"
        added = any(l.startswith("@@ -0,0 ") for l in lines)
        out.append((key, title, "added" if added else "changed", "\n".join(lines)))
    return out


rendered = render()
manifests = Path(os.environ.get("RUNE_WORK") or tempfile.mkdtemp(), "kubernetes-manifests.yaml")
manifests.write_text(rendered)
diff = run(KUBECTL + NS + ["diff", "-f", str(manifests)], ok=(0, 1))
finish("kubectl", f"Manifests in {path}", rendered, objects(diff.stdout),
       lambda: run(KUBECTL + NS + ["apply", "-f", str(manifests)]), inp("mode", "plan"))
