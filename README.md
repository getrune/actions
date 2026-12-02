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
| `core/wait` | Waits until an address or port answers, such as after a deploy, and fails if it does not in time |
| `core/notify` | Posts a message to a Slack, Mattermost, Discord or JSON webhook whose address is a variable |

The checks write a row for each thing they look at, with its state (`ok`, `behind` or `bad`) and facts such as the status, time taken or days left. Give a dashboard a read-only task that uses them, and they show there; with the input **fail**, a bad row also fails the run, to stop a workflow.

They need `python3` on the worker, and nothing beyond its standard library. Rune does not send them to a worker without it.

## Writing one

`src/<pack>/<name>.py` is an action's script, starting with `ACTION = {...}`: its description, inputs and what it needs. `from rune import ...` gives it the helpers in [`lib/rune.py`](lib/rune.py): `inp()` for an input, `row()` to report a thing, `output()` for later commands, `fail()`. Then:

```bash
python3 build.py              # writes <pack>/<name>.yaml from each source
python3 -m unittest -v        # in tests/: runs each script as Rune does, and checks its rows
```

`build.py` puts the helpers into each script, so every YAML file stands alone; never edit those by hand. CI fails if one is not what its source makes. An action that needs a library from PyPI says `"run": "uv"` with pinned `"uv": {"dependencies": [...]}`, and the worker then needs uv; the rest use the standard library only.
