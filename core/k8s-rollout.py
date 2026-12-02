from rune import inp, items, number, row, fail
import json, subprocess, time

KUBECTL = ["kubectl"] + (["--context", inp("context")] if inp("context") else [])


def deployments(ns, names):
    cmd = KUBECTL + ["get", "deployments", "-n", ns, "-o", "json"] + names
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        fail(f"kubectl get deployments: {p.stderr.strip()}")
    doc = json.loads(p.stdout)
    return doc.get("items", [doc] if doc.get("kind") == "Deployment" else [])


def judge(d):
    """state, summary, facts"""
    spec, st, meta = d.get("spec", {}), d.get("status", {}), d["metadata"]
    want = spec.get("replicas", 1)
    updated, ready, available = (st.get(k, 0) for k in ("updatedReplicas", "readyReplicas", "availableReplicas"))
    facts = {"replicas": want, "updated": updated, "ready": ready, "available": available,
             "image": ", ".join(c.get("image", "") for c in spec.get("template", {}).get("spec", {}).get("containers", []))}
    for c in st.get("conditions", []):
        if c.get("type") == "Progressing" and c.get("reason") == "ProgressDeadlineExceeded":
            return "bad", f"stuck: {c.get('message', 'progress deadline exceeded')}", facts
    if st.get("observedGeneration", 0) < meta.get("generation", 0):
        return "busy", "not yet seen by its controller", facts
    if updated == want and ready == want and available == want and st.get("replicas", want) == want:
        return "ok", f"{ready}/{want} ready", facts
    return "busy", f"{updated}/{want} updated, {ready} ready, {available} available", facts


ns, names, wait = inp("namespace", "default"), items("deployments"), number("wait", 0)
until = time.monotonic() + wait
while True:
    found = deployments(ns, names)
    if not found:
        fail(f"no deployments in {ns}" + (f" called {', '.join(names)}" if names else ""))
    judged = [(d["metadata"]["name"], *judge(d)) for d in found]
    if not wait or time.monotonic() >= until or all(s != "busy" for _, s, _, _ in judged):
        break
    print("; ".join(f"{n}: {summary}" for n, state, summary, _ in judged if state == "busy"), flush=True)
    time.sleep(3)

for name, state, summary, facts in judged:
    row(f"{ns}/{name}", state, summary, title=name, group=ns, facts=facts)
not_done = [n for n, s, _, _ in judged if s != "ok"]
if wait and not_done:
    fail(f"not rolled out in {wait:g} s: {', '.join(not_done)}")
