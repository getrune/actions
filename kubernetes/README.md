# Kubernetes

Actions that say what a deploy to Kubernetes would change, object by object, before it changes anything, so that whoever approves it sees the diff, and that apply only what was approved.

| Action | Asks | Needs on the worker |
|---|---|---|
| `kubernetes/kubectl` | `kubectl diff` of a folder of manifests, or with `kustomize`, of `kubectl kustomize`; then `kubectl apply` | `kubectl`, and a kubeconfig for the cluster |
| `kubernetes/helm` | `helm diff upgrade` (the [helm-diff](https://github.com/databus23/helm-diff) plugin) and `helm template`; then `helm upgrade --install` | `helm` with helm-diff, and a kubeconfig for the cluster |

Each says a row for each object that would change, with its diff as the body, and a summary whose `planHash` is a hash of what would be applied and what that changes. The diff never shows a Secret's data: kubectl and helm-diff hide it. The hash is also of the manifests themselves, which are never shown, so a changed Secret changes the plan even though its diff does not show how.

## Using it

```bash
rune apply -f https://github.com/getrune/actions --path kubernetes --project Shop
```

Plan in a read-only step and apply in a gated one. When the gated step's approval is asked for, Rune keeps the plan step's rows with it, and approvers see each object's diff. The apply step plans again and applies only if that is the plan that was approved (`RUNE_APPROVED_PLAN`); otherwise it applies nothing and fails, and the plan has to be approved again.

```yaml
version: 1
type: Task
name: Plan (Kubernetes)
readOnly: true
repository: { url: "https://github.com/acme/shop", ref: main }
commands:
  - uses: kubernetes/kubectl
    with: { path: k8s, namespace: "shop-{{ .Env.RUNE_ENVIRONMENT }}" }
---
version: 1
type: Task
name: Apply (Kubernetes)
repository: { url: "https://github.com/acme/shop", ref: main }
commands:
  - uses: kubernetes/kubectl
    with: { path: k8s, namespace: "shop-{{ .Env.RUNE_ENVIRONMENT }}", mode: apply }
---
version: 1
type: Workflow
name: Ship (Kubernetes)
steps:
  - { id: plan, task: Plan (Kubernetes), environment: prod }
  - { id: apply, task: Apply (Kubernetes), environment: prod, dependsOnSteps: [plan] }
```

with an approval policy on `prod`, or on the apply task.

## What to know

- `kubectl diff` hides Secrets' data from kubectl 1.19 on. Use a kubectl at least that new.
- A chart that uses `rand`, `uuidv4`, `genCA` or `lookup` renders differently each time, so its plan never matches the one approved, and apply always refuses. Pin such values in its values files.
- Plan and apply are two steps, so the cluster can change between them. `kubectl` applies the very manifests it hashed; `helm` renders the chart again when it upgrades, from the same files.
- Each action's script is `<name>.py` beside its document. What the two share is [`lib/plan.py`](lib/plan.py), which each names with `modules: [lib/plan.py]`.
