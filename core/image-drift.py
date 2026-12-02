from rune import inp, items, row, finish, fail
import base64, json, os, re, subprocess, urllib.error, urllib.parse, urllib.request

ACCEPT = ", ".join([
    "application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json",
])


def sh(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        fail(f"{' '.join(cmd[:3])}: {p.stderr.strip()}")
    return p.stdout


def parse(ref):
    """registry, repository, tag, digest of an image reference, as docker reads it."""
    ref, _, digest = ref.partition("@")
    name, tag = ref, "latest"
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        registry, repo = first, rest
    else:
        registry, repo = "registry-1.docker.io", name
    if registry == "registry-1.docker.io" and "/" not in repo:
        repo = "library/" + repo
    return registry, repo, tag, digest or None


def digests(text):
    return set(re.findall(r"sha256:[0-9a-f]{64}", text or ""))


def latest(registry, repo, tag):
    """The digest the registry gives for repo:tag now."""
    scheme = "http" if registry.split(":")[0] in ("localhost", "127.0.0.1") else "https"
    url = f"{scheme}://{registry}/v2/{repo}/manifests/{tag}"
    headers = {"Accept": ACCEPT, "User-Agent": "rune-actions"}
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers, method="HEAD"), timeout=20) as r:
                return r.headers.get("Docker-Content-Digest")
        except urllib.error.HTTPError as e:
            challenge = e.headers.get("WWW-Authenticate", "")
            if e.code != 401 or attempt or not challenge.lower().startswith("bearer"):
                raise
            headers["Authorization"] = "Bearer " + token(challenge, repo)


def token(challenge, repo):
    p = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
    q = urllib.parse.urlencode({"service": p.get("service", ""), "scope": p.get("scope", f"repository:{repo}:pull")})
    req = urllib.request.Request(f"{p['realm']}?{q}", headers={"User-Agent": "rune-actions"})
    user, password = os.environ.get("DOCKER_USERNAME"), os.environ.get("DOCKER_PASSWORD")
    if user and password:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode())
    with urllib.request.urlopen(req, timeout=20) as r:
        doc = json.load(r)
    return doc.get("token") or doc.get("access_token")


def running():
    """(name, image reference, digests it runs) for each container looked at."""
    if inp("source", "docker") == "kubernetes":
        ns, names = inp("namespace", "default"), items("deployments")
        deps = json.loads(sh("kubectl", "get", "deployments", "-n", ns, "-o", "json", *names))
        deps = deps.get("items", [deps] if deps.get("kind") == "Deployment" else [])
        pods = json.loads(sh("kubectl", "get", "pods", "-n", ns, "-o", "json"))["items"]
        out = []
        for d in deps:
            match = d["spec"].get("selector", {}).get("matchLabels", {})
            mine = [p for p in pods if all(p["metadata"].get("labels", {}).get(k) == v for k, v in match.items())]
            for c in d["spec"]["template"]["spec"]["containers"]:
                ids = " ".join(s.get("imageID", "") for p in mine for s in p.get("status", {}).get("containerStatuses", []) if s["name"] == c["name"])
                out.append((f"{ns}/{d['metadata']['name']}/{c['name']}", c["image"], digests(ids)))
        return out
    names = items("containers") or sh("docker", "ps", "--format", "{{.Names}}").split()
    out = []
    for n in names:
        image, image_id = sh("docker", "inspect", "--format", "{{.Config.Image}} {{.Image}}", n).split()
        out.append((n, image, digests(sh("docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image_id))))
    return out


states = []
for name, image, have in running():
    registry, repo, tag, pinned = parse(image)
    facts = {"image": image, "running": ", ".join(sorted(have)) or "unknown"}
    if pinned:
        states.append(row(name, "ok", "pinned to a digest", title=name, facts=facts))
        continue
    try:
        now = latest(registry, repo, tag)
    except Exception as e:
        states.append(row(name, "unknown", f"the registry did not say: {getattr(e, 'reason', e)}", title=name, facts=facts))
        continue
    facts["tag"] = now
    if not have:
        states.append(row(name, "unknown", "cannot tell what digest it runs", title=name, facts=facts))
    elif now in have:
        states.append(row(name, "ok", f"{tag} is what runs", title=name, facts=facts))
    else:
        states.append(row(name, "behind", f"{tag} has moved on", title=name, facts=facts))
finish(states)
