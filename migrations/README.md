# Migrations

Actions that ask a framework what it would do to a database, and report it as rows: each migration the database has not had, with the SQL it would run; changes to the models that no migration has; changes to the database that its migrations did not make; and a summary.

| Action | Asks | Needs on the worker |
|---|---|---|
| `migrations/ef-core` | `dotnet ef migrations list`, `migrations script`, `migrations has-pending-model-changes`, `database update`, `dbcontext scaffold` | `dotnet`, and dotnet-ef (a local tool manifest is restored); or, with `dockerfile`, Docker, and an image of the project's with both |
| `migrations/django` | `manage.py showmigrations --plan`, `sqlmigrate`, `makemigrations --check --dry-run`, and in `manage.py shell`, `migrate` and `inspectdb` | the project's Python, named by the `python` input |
| `migrations/prisma` | `prisma migrate status`, `prisma migrate diff` | Node, and the project's Prisma (6 or 7) |

They only read the database. Two things are written elsewhere:
- To say what a model change is, EF Core writes the migration it would add into a folder of the run's own. EF also rewrites the project's model snapshot when it does that, so the adapter puts the snapshot back as it was.
- To find changes to the database that its migrations did not make, each adapter uses a shadow database (below), and changes it freely.

## Using it

```bash
rune apply -f https://github.com/getrune/actions --path migrations --project Shop
```

or, in Rune, **Actions → Import from a repository**, with the path `migrations`.

Use an action in a task that checks out the repository, with `path` set to the project's folder. For EF Core on a worker without .NET, set `dockerfile` (and `dockerTarget`, `dockerContext`) to a Dockerfile of the project's whose image has the SDK and dotnet-ef, such as the build stage of the one that bundles its migrations: `dotnet` runs in a container of it, with the run's folder at the same path and on the worker's network. Set `dockerCache` to a place in a registry, such as `registry.example.com/build-cache:migrations`, to share that build's layers between workers. Each action reads the database from the variables the project already uses. For EF Core this is `DATABASE_URL`, or the variable named in `connectionVariable`; a `postgres://` URL there is converted to an Npgsql connection string. Give it a role that can only read.

Each action's script is `<name>.py` beside its document. What the three share, how an adapter reads its inputs, runs the framework's commands and writes its rows, is [`lib/adapter.py`](lib/adapter.py), which each document names with `modules: [lib/adapter.py]`, so Rune puts it beside the script. They need `python3` on the worker and nothing beyond its standard library, with a Rune that reads an action's script and modules from files beside its document.

Some checks need a shadow database: an empty database that nothing else uses, on the same kind of server. It is given as `SHADOW_DATABASE_URL`, except that Prisma 7 reads it from `shadowDatabaseUrl` in `prisma.config.ts`. Without one, the rows of those checks are `unknown`. They are:
- Prisma's check for model changes.
- Every adapter's check for changes to the database that its migrations did not make.

### Changes its migrations did not make

None of these frameworks has a command that compares a database with the migrations it has had. With `mode: plan`, each adapter has the framework compare it with a database that only those migrations were applied to:

| Adapter | How it makes that database | How the two are compared |
|---|---|---|
| Prisma | `migrate diff --from-migrations`, given only the migrations the database has had, replays them into the shadow database | the same `migrate diff`, `--to-config-datasource` (Prisma 6: `--to-schema-datasource`): the SQL that turns one into the other |
| EF Core | `database update <the last migration the database has had> --connection <the shadow database>` | `dbcontext scaffold` of each, and a diff of the classes and configuration it writes, entity by entity |
| Django | in `manage.py shell`, so that it is the project's settings: the shadow database's tables are dropped, and `migrate` takes each app to the last migration the database has had | `inspectdb` of each, with the indexes and constraints Django's introspection finds, table by table |

So what is reported is what the framework can see. `inspectdb` and `dbcontext scaffold` do not describe everything a database has, such as views, triggers or functions, and a change to those is not found. A change a migration's own SQL made is not a change its migrations did not make.

## Planning, approving, applying

This is a workflow that plans the Django migrations a production database has not had, then applies them once they are approved, and a dashboard of the plan. Import the actions first, then this, changing what is yours: the environment, where the project is, and how its Python is run. Its plan task is marked read-only, which needs an admin, so it runs in a protected environment without waiting, and its apply task is held by the environment's approval. Give the tasks `SHADOW_DATABASE_URL` as well, and the plan also finds changes made to prod outside its migrations.

```yaml
version: 1
type: Environment
name: prod
approvalPolicy: { count: 1 }
---
version: 1
type: Task
name: Plan migrations
description: Which migrations prod has not had, and the SQL each would run
readOnly: true
environments: [prod]
defaultEnvironment: prod
commands:
  - { uses: migrations/django@current, with: { path: ., mode: plan } }
---
version: 1
type: Task
name: Apply migrations
description: Applies them, if they are what was approved
environments: [prod]
defaultEnvironment: prod
commands:
  - { uses: migrations/django@current, with: { path: ., mode: apply } }
---
version: 1
type: Workflow
name: Migrate
description: Plan, approve what it found, apply
environments: [prod]
defaultEnvironment: prod
steps:
  - { id: plan, task: Plan migrations }
  - { id: apply, task: Apply migrations }
---
version: 1
type: Dashboard
name: Migrations
description: What prod's database has not had, and what was done to it outside its migrations
environments: [prod]
refreshMinutes: 15
panels:
  - title: By environment
    task: Plan migrations
    view: matrix
    button: { workflow: Migrate, label: Plan and apply, when: [behind] }
  - { title: Details, task: Plan migrations, view: cards }
```

1. The plan step (`mode: plan`) reports what is pending.
2. When the apply step is reached, the approval request keeps what the plan step reported: every row with a body or a `planHash`. Approvers see each migration's SQL on the request. This is kept as it was when the request was opened.
3. Once it is approved, Rune gives the apply run `RUNE_APPROVED_PLAN`, the plans that were in front of the approvers. Only the server sets this; a variable of the same name is dropped.
4. The apply step (`mode: apply`) plans again. If what is pending now has another plan, for example because a migration was added or changed after the plan step, it fails without applying anything. Otherwise it applies the migrations with the framework's own command (`dotnet ef database update`, `manage.py migrate`, `prisma migrate deploy`), so the framework's record of what is applied stays right.

Its dashboard shows the plan task's newest report in each environment it lists: what each database has not had, with the SQL, and what was done to it outside its migrations. Opening it plans again when the last plan is older than `refreshMinutes`. Whoever watches it is told when something becomes a problem, such as a table that a migration did not make. A pending migration is `behind`, not a problem, so it is shown but nobody is told.

A run with `mode: apply` that was not approved with a plan has no `RUNE_APPROVED_PLAN`, and applies what is pending: that is for environments that do not ask for approval.

## What it reports

These rows are the contract a migrations adapter keeps; a new framework's adapter writes the same rows, and can use [`lib/adapter.py`](lib/adapter.py) to.

| Row | `id` | `group` | `state` | `body` |
|---|---|---|---|---|
| A migration not yet applied | `<fw>:<migration>` | `pending` | `behind` | `sql`: what it runs |
| Model changes without a migration | `<fw>:model` (Django: `django:model:<app>`) | `model-drift` | `bad`, or `unknown` if it could not check | what the migration that would be written does |
| A change to the database its migrations did not make (`mode: plan` only) | `<fw>:schema:<table or entity>`, or `<fw>:schema` when there are none or it could not check | `schema-drift` | `bad`; `ok` if there are none; `unknown` if it could not check | `diff` of how the framework describes it, or `sql` (Prisma) that makes it |
| Summary | `<fw>:summary` | | the worst of the above, or `ok` | |

The summary's facts are `framework`, `version`, `pending` and `planHash`. `planHash` is the sha256 of each pending migration's id and SQL, in order. It is also given to later commands as the output `MIGRATION_PLAN_HASH`, so that what is approved can be compared with what is about to be applied.

## Testing

`uv run check.py` checks that each document is one Rune takes, and that its script and `lib/adapter.py` compile. The tests in `tests/` do not run these actions: each needs its framework, a project that uses it, and a database.
