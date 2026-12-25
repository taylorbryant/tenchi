# Tenchi

[![CI](https://github.com/taylorbryant/tenchi/actions/workflows/ci.yml/badge.svg)](https://github.com/taylorbryant/tenchi/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/tenchi.svg)](https://pypi.org/project/tenchi/)
[![Python](https://img.shields.io/pypi/pyversions/tenchi.svg)](https://pypi.org/project/tenchi/)

**A contract-first Python framework for humans and agents.**

Tenchi keeps Pydantic validation at the boundary, behavior in plain async
functions, and infrastructure behind `typing.Protocol` ports. A contract
describes an HTTP operation; `route()` binds it to a use case; your application
wires the dependencies.

The same development workflow lets you inspect a feature, preview its
structure, implement behavior, and review checks and compatibility evidence.

> **Pre-1.0 software.** Minor releases may change public APIs. Read
> [stability and releases](https://tenchi.io/stability) before adopting Tenchi
> for a long-lived service.
>
> **Upgrading to 0.20** — In direct `ToolRunner.call()` handlers, catch
> `tenchi.ToolInputError` in place of Pydantic's `ValidationError`. See
> [tool error handling](https://tenchi.io/tools) for the safe issue fields.

[Documentation](https://tenchi.io/) ·
[First application](https://tenchi.io/getting-started) ·
[How Tenchi works](https://tenchi.io/concepts) ·
[Development workflow](https://tenchi.io/agents)

## Build and run an application

Tenchi requires Python 3.12+, Pydantic 2.10+, and typing-extensions 4.13+.
Create a working application with
[uv](https://docs.astral.sh/uv/):

```shell
uvx tenchi new my_app
cd my_app
uv sync
uv run tenchi check
uv run tenchi dev
```

The default starter includes the todos API, SQLite and memory adapters,
tests, and OpenAPI checks. It also includes `AGENTS.md`, project-local MCP
configuration, and `tenchi.toml` so people, agents, and CI share the
same application conventions and verification requirements.

With Tenchi 0.21 (in development), `tenchi new my_app --with jobs` adds an empty
job group, snapshot, test, and verification stage. Use `--with tools` for
application tools or combine both flags. `--full` includes all optional modules.

Call the generated todos API from another terminal:

```shell
curl -i \
  -H 'content-type: application/json' \
  -d '{"title":"Buy milk"}' \
  http://127.0.0.1:8000/todos
```

Open [Swagger UI](http://127.0.0.1:8000/docs) to inspect and call the same API
in a browser. The [first-application guide](https://tenchi.io/getting-started)
follows this request through the generated code and makes one behavior change.

## Make a reviewable change

1. Inspect the affected feature with `uv run tenchi map --feature todos` and
   read the source and tests it identifies. In 0.21, copy a node ID from
   `tenchi map --json` to focus on related code, for example
   `tenchi map --impact port:todos.TodoRepository`.
2. Declare the boundary in a contract and preview generated files with
   `tenchi make ... --dry-run` before creating them.
3. Implement behavior in plain Python, wire dependencies explicitly, and
   write tests for the requirement.
4. Run `uv run tenchi check` for policy, formatting, lint, types, tests,
   architecture, and snapshot drift. In 0.21, the `policy` step catches
   missing `[verify]` entries for jobs, tools, and evaluations even before
   your first Git commit. Review compatibility before accepting new snapshots.
5. Run `uv run tenchi verify --base-ref <historical-ref>` against the commit
   before the change, then review its receipt alongside the code and tests.

Use the pull-request base, previous push, or previous release for the
historical ref. `verify` needs committed baseline snapshots. A passing result
records the configured checks and compatibility evidence; reviewers still
judge whether the behavior and assertions meet the requirement.

Check commands load installed tools without adding the current directory or
inherited `PYTHONPATH` to Python's search path. Put generated artifacts in
the project's `.gitignore`. Local Git excludes cannot hide untracked files
from `verify`, and source links must resolve inside the application root.

The pytest step clears inherited `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, and
`PYTHONPATH`; configure test selection, plugins, and import paths in the project.

Keep Python modules under `app/features`, `app/shared`, `app/infra`, or
`app/server`. Doctor checks `app/__init__.py` and `app/features/__init__.py`
against the same dependency rules as shared code.

Generated CI verifies pull requests against their base commit and pushes to
`main` against the commit before the push. Only the first push, which has no
historical baseline, runs local checks alone with an explicit notice.

[Agents](https://tenchi.io/agents) use these same commands with
`--json`, or access inspection, previews, and verification through the
[agent MCP server](https://tenchi.io/mcp). You choose the agent and
model provider.

## The application model

Every HTTP operation follows the same path:

```text
validated input -> contract + route -> async use case -> app-owned port -> adapter
```

JSON Schema payload `format` entries are descriptive; Pydantic types and
validators enforce format constraints. Optional jsonschema format packages do
not change accepted values. JSON responses still undergo runtime schema checks
and Pydantic revalidation before the request context exits.

A Pydantic model defines the boundary data:

```python
# app/features/todos/schemas.py
from pydantic import BaseModel, Field


class CreateTodo(BaseModel):
    title: str = Field(min_length=1)


class Todo(BaseModel):
    id: str
    title: str
    completed: bool
```

A contract declares the HTTP operation:

```python
# app/features/todos/contracts.py
from tenchi.contracts import contract

from .schemas import CreateTodo, Todo


create_todo_contract = contract(
    method="POST",
    path="/todos",
    request=CreateTodo,
    response=Todo,
    status=201,
)
```

The use case contains the behavior. Its context is an application-owned frozen
dataclass, so dependencies stay visible and type checked:

```python
# app/features/todos/use_cases/create_todo.py
from app.server.context import AppContext

from ..schemas import CreateTodo, Todo


async def create_todo(request: CreateTodo, context: AppContext) -> Todo:
    return await context.todos.create(title=request.title)
```

The route makes the binding explicit:

```python
# app/features/todos/routes.py
from tenchi.routes import route, route_group

from .contracts import create_todo_contract
from .use_cases.create_todo import create_todo


routes = route_group(
    route(create_todo_contract, create_todo),
)
```

`route()` checks the function signature during application composition. At
runtime, Tenchi validates input before the use case and validates its result
before the request scope commits. The same contract can also drive OpenAPI and
the typed Python client. OpenAPI separates input and output components when a
nested model has different validation and serialization schemas. The server
and client reject non-finite request numbers. Use matching
parameter types for Starlette's `int`, `float`, and `uuid` path converters.

JSON responses are checked against their published schema and read back through
Pydantic before committing, including when a use case returns an existing model.
Response field aliases must be readable by that same model; use `Field(alias=...)`
for shared wire names. See [successful responses](https://tenchi.io/responses).

Read [How Tenchi works](https://tenchi.io/concepts) for the complete mental
model or [Build a feature](https://tenchi.io/build-a-feature) to carry an
operation through persistence and tests.

Continue with [Secure the todos API](https://tenchi.io/secure-todos) to add
authentication, owner-scoped storage, and tests for cross-user isolation.
The [todos example](https://github.com/taylorbryant/tenchi/blob/main/examples/todos/app/server/hooks.py)
also demonstrates a simple API key check. Set `TODOS_API_KEY` to an ASCII key
to enable it. Non-ASCII keys return the declared 401 response.

## Add capabilities when you need them

The core model stays the same as the application grows:

- Add [errors](https://tenchi.io/errors),
  [authentication](https://tenchi.io/authentication), or the
  [typed client](https://tenchi.io/client) at the API boundary. A retryable
  response's `Retry-After` applies even when the error omits it from its
  declared headers.
- Run the same use cases from [workers and scripts](https://tenchi.io/execution),
  [background jobs](https://tenchi.io/jobs), or
  [operational tasks](https://tenchi.io/tasks). Job serialization must
  preserve the validated request value through a strict JSON round trip.
- Add [idempotency](https://tenchi.io/idempotency),
  [observability](https://tenchi.io/observability), and
  [deployment checks](https://tenchi.io/production) when preparing to ship.
  `verify_idempotency_store()` checks that replay retention starts at
  completion, even when work takes part of the reservation lease.
- Expose selected use cases as [application tools](https://tenchi.io/tools),
  serve them through [application MCP](https://tenchi.io/tool-mcp), or add
  [evaluations](https://tenchi.io/evaluations) when the application runs AI
  behavior. Direct callers of `ToolRunner.call()` can catch `ToolInputError`
  and report the tool name and issue types without logging rejected input.

Adopt these runtime capabilities individually. Select optional feature modules
with `tenchi make feature invoices --with jobs --with tools`. In an existing
app, preview `tenchi make capability tools --dry-run --json` or, in 0.21,
`tenchi make capability jobs --dry-run --json`. Run the command without
`--dry-run` and follow its wiring, manifest review, and policy steps. The
generator leaves existing source files and `tenchi.toml` untouched.

Jobs, tasks, tools, and `execute()` call functions with `request` and `context`.
For a use case that also requires HTTP-specific `params`, `query`, or `headers`,
add an [input adapter](https://tenchi.io/execution#adapt-http-inputs) to reuse its
behavior from those entrypoints.

## When Tenchi fits

Choose Tenchi when you want humans and agents to make backend changes
through explicit contracts, predictable source structure, directly testable
behavior, and reviewable verification evidence. The application model stays
small, while development tooling is part of the framework's main workflow.

Choose another framework when you need WebSockets, HTML templates, an ORM,
admin UI, background runtime, or a large integration ecosystem as built-in
features. The [framework comparison](https://tenchi.io/comparisons) describes
the tradeoffs with FastAPI, Starlette, Litestar, and Django Ninja.

## Development

Contributors should read [AGENTS.md](AGENTS.md) for repository rules and
[PRODUCT.md](PRODUCT.md) for the framework's goals and design tradeoffs.
Tenchi prioritizes a development workflow that humans and agents can
understand and verify, built on a small, contract-first Python application model.

```shell
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

The documentation is a separate Next.js application in `docs/`. Run
`bun install` and `bun run check` from that directory to lint, type-check, test,
and build the static site.

Tenchi is available under the
[MIT License](https://github.com/taylorbryant/tenchi/blob/main/LICENSE).
