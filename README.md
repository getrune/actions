# Rune actions

Ready-made [Rune](https://github.com/getrune/get-rune) actions: checks that say what they found as rows Rune shows on dashboards and to approvers, and steps for workflows.

Each file is one action. Import a folder of them into a project:

```bash
rune apply -f https://github.com/getrune/actions --path core --project Shop
```

or, in Rune, **Actions → Import from a repository**. An imported action says where it came from, and **Update from its repository** shows what the repository would change now, before you take it.

A task can also use one without importing it. The commit `ref` names is read when a run is made, so it is part of what is approved. A task that runs by itself has to pin a commit:

```yaml
commands:
  - from: { url: https://github.com/getrune/actions, ref: main, path: core/http.yaml }
    with: { urls: "https://shop.example.com/health" }
```

## Core

| Action | What it does |
|---|---|
| `core/http` | Whether addresses answer with a fine status, in time, with the text they should have |
| `core/tls` | When certificates expire, and whether they are trusted: behind within 30 days, bad within 7 |
| `core/dns` | What names resolve to, from the worker, and whether that is what it should be |
| `core/tcp` | Whether ports accept connections, and how fast |
| `core/wait` | Waits until addresses or ports answer, such as after a deploy, and fails if one does not in time. Another command can say which, as `{{ .Outputs.NAME }}`: none is nothing to wait for |
| `core/notify` | Posts a message to a Slack, Mattermost, Discord or JSON webhook whose address is a variable |
| `core/disk` | How full disks are, by space and by inodes: behind past 80%, bad past 90% |
| `core/os-updates` | Updates the operating system has waiting, with apt, dnf or apk: behind when any are for security. Refreshes nothing, so needs no root |
| `core/systemd` | How systemd services are, or restarts them and waits until they run again; the agent's user's own with **user** |
| `core/backup-age` | The newest file each pattern finds, and whether it is too old or too small, such as an empty dump |
| `core/k8s-rollout` | Whether Deployments are rolled out: every replica updated, ready and available; busy while rolling, bad when stuck. Can wait for it |
| `core/image-drift` | Whether what runs, in Docker or a Deployment, is still what its image's tag is in the registry: behind when the tag has moved on |

The checks write a row for each thing they look at, with its state (`ok`, `behind` or `bad`) and facts such as the status, time taken or days left. Give a dashboard a read-only task that uses them, and they show there; with the input **fail**, a bad row also fails the run, to stop a workflow.

`core/systemd` needs `systemctl` on the worker, `core/k8s-rollout` `kubectl`, and `core/image-drift` `docker` or `kubectl`; give a kubeconfig with the action's `files`. `core/image-drift` asks the registry anonymously, or with `DOCKER_USERNAME` and `DOCKER_PASSWORD` when the run has them.

They need `python3` on the worker, and nothing beyond its standard library, with a Rune whose server reads an action's script from a file beside its document, and whose agent gives every command its helpers as `rune`. Rune does not send them to a worker without `python3`.

## Migrations

[`migrations/`](migrations/README.md) has actions that plan and apply a database's migrations with EF Core, Django or Prisma: each pending migration with the SQL it would run, model changes no migration has, and changes made to the database outside its migrations. The apply step applies nothing unless what is pending is still what was approved.

```bash
rune apply -f https://github.com/getrune/actions --path migrations --project Shop
```

## Kubernetes

[`kubernetes/`](kubernetes/README.md) has actions that plan and apply a deploy with `kubectl` (manifests or kustomize) or Helm: each object that would change, with its diff, Secrets' data hidden. The apply step applies nothing unless what it would change is still what was approved.

```bash
rune apply -f https://github.com/getrune/actions --path kubernetes --project Shop
```

## Examples

[`examples/`](examples/README.md) has whole setups to import and run as they are, built on these actions: DNS and certificate dashboards, plan, approve and apply migrations in Django, EF Core and Prisma, and deploys to Docker Compose, Kubernetes and systemd.

```bash
rune apply -f https://github.com/getrune/actions --path examples/tls --project Shop
```

## Writing one

An action is two files beside each other: `<pack>/<name>.yaml`, its document, and `<pack>/<name>.py`, its script, which the document names with `script: { file: <name>.py }`. Rune reads both at the same commit.

```yaml
version: 1
type: Action
name: core/http
description: Whether web addresses answer as they should
run: python3
inputs:
  - { name: urls, label: Addresses, required: true }
script: { file: http.py }
```

The script gets Rune's helpers with `from rune import inp, items, number, flag, row, output, secret, fail, finish`: `inp()` for an input, `row()` to report a thing, `output()` for later commands. Code several actions share goes in a file named with `modules: [../lib/x.py]`, which is put beside the script.

```bash
uv run check.py               # each document is one Rune takes, its script there and compiling
python3 -m unittest -v        # in tests/: runs each script as Rune does, and checks its rows
```

The tests give scripts [`tests/rune.py`](tests/rune.py) as `rune`, which has the same API as Rune's own. An action that needs a library from PyPI says `run: uv` and lists it, pinned, at the top of its script; the worker then needs uv. The rest use the standard library only.
