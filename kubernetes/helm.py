import re

from rune import inp, items
from plan import finish, run

release, chart = inp("release"), inp("chart")
ARGS = [release, chart]
for flag, value in (("--namespace", inp("namespace")), ("--version", inp("version")), ("--kube-context", inp("context"))):
    if value:
        ARGS += [flag, value]
for f in items("values"):
    ARGS += ["--values", f]

HEADER = re.compile(r"^(\S*), (\S+), (\S+) \((\S*)\) has (changed|been added|been removed):$")
STATUS = {"changed": "changed", "been added": "added", "been removed": "removed"}


def objects(out):
    """helm diff's output, by object: namespace, name, Kind (group) has
    changed, been added or been removed, then its lines."""
    found = []
    for line in out.splitlines():
        m = HEADER.match(line)
        if m:
            ns, name, kind, _, what = m.groups()
            found.append((f"{ns}/{kind}/{name}", f"{kind} {ns + '/' if ns else ''}{name}", STATUS[what], []))
        elif found and line.strip():
            found[-1][3].append(line)
    return [(key, title, status, "\n".join(lines)) for key, title, status, lines in found]


# What would be applied, to hash: never shown, as it has Secrets' data.
rendered = run(["helm", "template"] + ARGS).stdout
diff = run(["helm", "diff", "upgrade"] + ARGS + ["--allow-unreleased", "--detailed-exitcode", "--no-color"], ok=(0, 2),
           hint="It needs the helm-diff plugin: helm plugin install https://github.com/databus23/helm-diff")
finish("helm", f"Release {release}", rendered, objects(diff.stdout),
       lambda: run(["helm", "upgrade", "--install"] + ARGS), inp("mode", "plan"))
