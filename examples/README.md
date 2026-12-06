# Examples

Whole setups to import and run as they are: tasks, workflows, environments and dashboards built on the actions here. Each one works without changes against something real (public names and hosts, the small projects beside them, a public image), so you can see it run before you put in your own.

Import the actions an example uses, then the example:

```bash
rune apply -f https://github.com/getrune/actions --path core --project Shop
rune apply -f https://github.com/getrune/actions --path examples/tls --project Shop
```

| Example | What it does | Uses | The worker needs |
|---|---|---|---|
| [`dns`](dns/dns.yaml) | What names resolve to, and records (MX, TXT, CAA, CNAME, NS) as three public resolvers see them: behind while a change is on its way, bad when none has it. Every 15 minutes, on a dashboard | `core/dns`, and `dns/records`, an action of its own in the same file | `python3`, `dig` |
| [`tls`](tls/tls.yaml) | When certificates expire and whether they are trusted, every hour, with days left charted. A second panel asks badssl.com, to show what bad looks like | `core/tls` | `python3` |
| [`migrations/django`](migrations/django/migrate.yaml), [`ef-core`](migrations/ef-core/migrate.yaml), [`prisma`](migrations/prisma/migrate.yaml) | Plan the migrations prod's database has not had, approve their SQL, apply them only if they are still what was approved. A dashboard of what is pending | [`migrations/`](../migrations/README.md) | uv; the .NET 9 SDK; or Node 20 |
| [`deploy/compose`](deploy/compose/deploy.yaml) | Pull an image at a tag, `docker compose up`, wait until it answers, and say whether the tag has moved on since. Staging, then prod once approved | `core/wait`, `core/image-drift` | Docker with Compose, `python3` |
| [`deploy/kubernetes`](deploy/kubernetes/deploy.yaml) | Apply manifests, set the image's tag, and wait until every replica is rolled out. A dashboard of each environment's Deployments | `core/k8s-rollout`, `core/image-drift` | `kubectl` and a kubeconfig, `python3` |
| [`deploy/systemd`](deploy/systemd/deploy.yaml) | Install a release from git beside the last five, restart the unit, wait until it answers, and roll back with one click | `core/systemd`, `core/wait`, `core/http` | systemd, `python3`, an agent installed with sudo |
| [`fleet`](fleet/fleet.yaml) | Every hour, each machine tagged fleet says how full its disks are and which OS updates it has waiting, in a run of its own. Patch the fleet upgrades them all after one approval, and checks again | `core/disk`, `core/os-updates` | `python3`; to patch, apt and an agent installed with sudo |
| [`backup`](backup/backup.yaml) | Every night, pg_dump a Postgres database and keep the newest 14; every hour, say whether the newest backup is recent and not empty; every week, restore it into a database of its own and say what it holds, table by table | `core/backup-age` | `pg_dump`, `psql` and `python3`; variables `DATABASE_URL` and `RESTORE_URL` |
| [`services`](services/services.yaml) | Every five minutes, say whether each systemd service on a machine is running. The dashboard's Restart button, on one that is not, shows its last log lines, restarts it and waits until it runs | `core/systemd` | systemd, `python3`, an agent installed with sudo |

The migrations examples import the migrations pack instead of `core`, and need the database they plan against:

```bash
rune apply -f https://github.com/getrune/actions --path migrations --project Shop
rune apply -f https://github.com/getrune/actions --path examples/migrations/django --project Shop
rune set variable DATABASE_URL --project Shop     # postgres://user:password@host:5432/shop
```

Each file says at its top what to change for your own: names, hosts, images, the repository and the worker's tags. The deploy examples run on workers tagged `docker`, `kubernetes` or `web`, the migrations on one tagged `db`, the fleet on every one tagged `fleet`, the backups on one tagged `backups`, and the services on one tagged `services`.

## How they were tried

Each example was run on a Rune server with two workers: an agent on a Mac with Docker, uv, .NET 9 and Node 22, and an agent in a Debian container running systemd. DNS and certificates were asked of the internet. The migrations were planned, approved and applied against Postgres 17, and planned again to find nothing pending. The deploys went to Docker Compose, a k3s cluster and systemd, each to staging and then to prod through its approval, and systemd was rolled back. The fleet was tried on a server of its own, with four workers in Debian containers, two of them eight months behind: the first check found 3 and 31 updates waiting, one approval patched all four, and the next check found each up to date. The backups were tried on a server of their own too, with a worker in a Debian container and a Postgres 17 database of made-up shop data: the first check found no backup, then one was made, and the restore drill brought back all 25,280 rows of it. The services were tried on a worker in a Debian container running systemd, with nginx, cron and a small worker as its services: the worker was killed, the check found it failed, Restart brought it back, and the next check found all three running.

- Environments are the same in every example, `staging` and `prod`, with prod asking for one approval, so importing several leaves them as they are.
- A task that is read-only, or runs by itself, names the actions it uses with `@current`: pinned to their revision as of the import, as Rune requires.
- Rune refuses read-only for a task that runs in no environment, so the DNS and certificate checks run on a schedule of their own instead of being re-checked by their dashboard.
