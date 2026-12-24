# ruff: noqa: E501

"""File templates for ``tenchi new``.

The scaffold is the prescribed starter subset: one todos feature with
create/list use cases, protocol ports, SQLite runtime persistence, a memory
test adapter, explicit lifespan wiring, service routes, CI, and tests.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from ._targets import (
    OPTIONAL_CAPABILITY_TARGETS,
    FeatureCapability,
    present_module_path,
)

_PYPROJECT = """\
[project]
name = "__APP_NAME__"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = ["aiosqlite>=0.20", "tenchi"]

[dependency-groups]
dev = [
    "httpx>=0.27",
    "pyright>=1.1.390",
    "pytest>=8.0",
    "pytest-asyncio>=0.24",
    "ruff>=0.8",
    "tenchi[mcp]",
    "uvicorn>=0.30",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
testpaths = ["tests", "app"]
pythonpath = ["."]

[tool.ruff]
line-length = 88

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "SIM", "RUF"]

[tool.ruff.lint.isort]
known-first-party = ["app"]

[tool.pyright]
include = ["app", "tests"]
typeCheckingMode = "strict"
pythonVersion = "3.12"
"""

_VERIFICATION_POLICY = """\
schema_version = 1

[verify]
check = true
architecture = true
openapi = true
"""

_README = """\
# __APP_NAME__

A [Tenchi](https://github.com/taylorbryant/tenchi) application.

```sh
uv sync                 # install dependencies
uv run tenchi dev       # run the server with reload
uv run tenchi check     # run every project check
uv run tenchi routes    # list bound routes
uv run tenchi map       # inspect the application graph
uv run tenchi doctor    # check dependency direction and structure
uv run tenchi openapi --diff openapi.json
uv run tenchi openapi --write openapi.json
uv run tenchi verify --base-ref origin/main # produce a historical receipt
uv run tenchi mcp       # serve Tenchi tools to MCP-aware coding agents
```

Run `openapi --diff` before `openapi --write` replaces the baseline. In CI,
the generated workflow runs `verify` against the pull request's base commit or
the commit before a push to `main`, including pushes containing multiple commits.
An initial push has no historical baseline and runs `check` with an explicit
notice; an unavailable noninitial baseline fails CI. After accepting a snapshot
update, `tenchi verify --base-ref <ref>` reruns the checks and records
architecture plus every compatibility report against one commit.

Failed checks include bounded output from the project's validation commands.
That output is also included in verification reports; review it before sharing
because Tenchi does not redact what tests or scripts print.

Keep runtime artifacts in the project's `.gitignore`. Verification includes
untracked files hidden by local Git excludes and rejects source links outside
the application root. Check steps load installed tools without adding the
working directory or inherited `PYTHONPATH` to Python's initial import path.

The pytest step clears inherited `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, and
`PYTHONPATH`; configure selection, plugins, and import paths in the project.

`tenchi.toml` is the repository-owned definition of required verification
evidence. `verify` compares it with the selected Git baseline and enforces the
stronger current-or-historical requirement, so weakening a gate cannot skip
that gate in the same change.

When the application adds background jobs, application tools, or AI
evaluations, compose them in `app/server/jobs.py`, `app/server/tools.py`, or
`app/server/evaluations.py`. Review changes with `--diff` against the saved
manifest before accepting them with `tenchi jobs --write jobs.json`,
`tenchi tools --write tools.json`, or `tenchi eval snapshot --write
evaluations.json`, and set the matching `[verify]` stage to `true` in
`tenchi.toml`. Operational tasks compose in `app/server/tasks.py` and deployment
preflight checks in `app/server/preflight.py`.

Select optional feature files explicitly, for example:
`uv run tenchi make feature invoices --with jobs --with tools --dry-run`.
Existing server modules do not select capabilities for a new feature.
For first-time setup, preview `uv run tenchi make capability jobs --dry-run --json`
or `uv run tenchi make capability tools --dry-run --json`. Run it without
`--dry-run` and follow the wiring and verification-policy steps. Each command
creates a server group, snapshot, and snapshot test. Existing files stay intact.

The API persists to `__APP_NAME__.db` by default. Override the location with
`__APP_ENV_PREFIX___DATABASE`. With the development server running, browse
Swagger UI at http://127.0.0.1:8000/docs.

The checked-in `.mcp.json` registers `uv run tenchi mcp --root .` for clients
that support project-local MCP configuration. The same inspection and
validation operations remain available through the CLI.
"""

_AGENTS = """\
# Tenchi application guide

This application uses Tenchi's prescribed architecture: contracts define the
HTTP boundary, plain async use cases own behavior, protocols describe required
infrastructure, and server composition wires concrete adapters.

Framework agent workflow: https://tenchi.io/agents

## Working loop

1. Run `uv run tenchi map --feature <name> --json`, then read the feature's
   schemas, contracts, routes, use cases, ports, and tests before changing it.
   Use `uv run tenchi map --impact <node-id> --json` with an exact node ID
   to find related bindings, adapters, and tests. Check unresolved references.
2. Prefer `uv run tenchi make feature <name> --dry-run` and
   `uv run tenchi make use-case <feature> <name> --dry-run` before creating
   framework-shaped files manually. When a contract exists, pass
   `--from-contract app.features.<feature>.contracts:<contract_name>` to derive
   the exact use-case boundary. Implement the generated behavior, replace its
   failing test without renaming the test function, and remove both
   `# tenchi: incomplete` markers before treating the change as complete. When
   the requested structure needs its own evidence, create it with
   `--plan .tenchi/changes/<name>.json --base-ref <ref>` and retain the
   returned `plan_id` outside the edited worktree.
   Select optional feature files with repeatable `--with` flags, such as
   `--with jobs --with tools`; tasks and evaluations are also supported.
   Server modules do not opt a feature into them. Preview first-time setup with
   `uv run tenchi make capability jobs --dry-run --json` or
   `uv run tenchi make capability tools --dry-run --json`, then create the
   files and follow the composition, snapshot, and policy steps.
3. Keep explicit wiring visible in `app/server/routes.py`,
   `app/server/runtime.py`, `app/infra/port_wiring.py`, and
   `app/server/asgi.py`, plus `app/server/jobs.py`, `app/server/tasks.py`,
   `app/server/tools.py`, `app/server/evaluations.py`, `app/server/preflight.py`,
   `app/server/webhooks.py`, and `app/server/mcp.py` when the application has
   added those capabilities.
4. Run `uv run tenchi check` after a coherent change and treat every failed
   step as unfinished work.
5. Finish with `uv run tenchi verify --base-ref <ref> --json`, adding
   `--change-plan <path>` when one was created, and using the pull request base,
   previous push, or previous release as `<ref>`. With a change plan, use its
   recorded `baseline.commit` even if the original ref has moved. Treat a failed
   check, change plan, weakened `tenchi.toml`, architecture diagnostic, unresolved
   relationship, or incompatible boundary as unfinished work. The receipt
   records the exact source-tree digest and fails if project-owned checks or
   imports leave that tree changed at a verification checkpoint. A change plan
   also requires pytest to collect the exact generated test and report every
   invocation as passed; do not rename, skip, or xfail that test.

Use `--json` with `tenchi map`, `tenchi routes`, `tenchi doctor`,
`tenchi check`, `tenchi verify`, and `tenchi make ...` when structured output is
more useful than terminal text. On an expected failure before the command can
build its normal result, parse the versioned `operation_error` object from
stdout and branch on its stable `code`; the process still exits nonzero.
Failed check steps include bounded command output, also retained in verification
reports. Do not assume Tenchi redacts values printed by tests or scripts.

For MCP-aware agents, `.mcp.json` registers the app-local Tenchi server. Its
`app_map`, `routes`, `doctor`, `openapi_diff`, `make_preview`, `check`, and
`verify` tools return the same versioned results, and `jobs`, `tools`,
`preflight`, `evaluation_list`, `task_list`, and the matching diff tools become
useful once the application composes those capabilities. Inspection and
preview tools never write application files; `check` and `verify` run the
project's normal validation commands. Task and evaluation execution stay
disabled unless an operator starts the server with `--allow-task-runs` or
`--allow-evaluation-runs`. The agent still makes ordinary, reviewable source
edits.

## Placement and dependency direction

- `app/features/<feature>/contracts.py` owns HTTP declarations.
- `schemas.py` owns Pydantic boundary and domain models.
- `ports.py` owns `typing.Protocol` interfaces needed by the feature.
- `policy.py` owns pure authorization rules for subjects in the feature.
- `routes.py` binds contracts to use cases; it never imports infrastructure.
- `use_cases/` contains one plain async function per workflow. Use cases may
  depend on schemas, ports, policies, shared code, and `app.server.context`, but
  never concrete infrastructure, routes, or the Tenchi/Starlette runtime.
- When added, `tasks.py`, `jobs.py`, `tools.py`, and `evaluations.py` give
  selected use cases stable operational, durable-message, machine-facing, and
  evaluation contracts; none of them imports infrastructure or server
  composition, and handlers are bound at server composition.
- `app/infra/` implements ports and never imports use cases, contracts, routes,
  or server composition.
- `app/server/` is the composition root and may import every application layer.
  Shared lifespan/context wiring lives in `runtime.py`; `context.py`,
  `routes.py`, and `asgi.py` are required, and the other server modules exist
  only for capabilities the application has adopted.
- Keep application modules under `features/`, `shared/`, `infra/`, or `server/`.
  Keep `app/__init__.py` and `app/features/__init__.py` free of feature,
  infrastructure, and server imports. They follow the same rules as `app/shared/`.

Authentication belongs in boundary hooks. Authorization belongs in use cases
and pure policy functions. Declare every expected `AppError` on its contract or
route group; undeclared application errors intentionally become framework 500s.
Use matching types for numeric and UUID path converters. Keep request numbers
finite. Job serializers must preserve the validated value when read back.
JSON responses must satisfy their published schema and revalidate from the
emitted bytes before the request scope commits; response field aliases must be
readable by the same model. Contract examples are public documentation, so use
realistic placeholder values and never credentials or production payloads.
JSON Schema payload `format` keywords are annotations; Pydantic types and
validators enforce format constraints independently of optional packages.
Contracts marked `webhook=True` require an exact-body verifier binding in
`create_app(webhooks=...)`. Unexpected verifier errors must unwind the request
context and become generic 500s, never request-validation 422s.
Application tools receive identity through context
wiring, never model-supplied input, and their safety annotations never
authorize a call. Catch `ToolInputError` for invalid `ToolRunner.call()` input.
Use its issue types for diagnostics without logging the input.
Evaluators return only normalized scores and usage. Keep
`tenchi eval run` separate from deterministic checks because it may call
providers and incur cost.

## Change checklist

`check` and `verify` clear inherited `PYTEST_ADDOPTS`, `PYTEST_PLUGINS`, and
`PYTHONPATH` for pytest. Keep test configuration in the project.
All check steps load installed tools without prepending the working directory
or inheriting `PYTHONPATH`. Use the project's `.gitignore` for runtime files.
Local Git excludes do not remove files from verification. Source symlinks
must resolve inside the application root.

- Update the contract, use case, route binding, tests, and OpenAPI snapshot
  together when an operation changes.
- Test use cases directly with memory adapters; use `tenchi.testing` for HTTP
  integration tests so lifespan resources run.
- Run `tenchi openapi --diff openapi.json` before replacing the snapshot with
  `tenchi openapi --write openapi.json`; the command loads
  `app.server.routes:api_routes` and discovers the literal `OPENAPI_*`
  declarations in that module.
- When the application has jobs, tools, or evaluations, run `tenchi jobs --diff
  jobs.json`, `tenchi tools --diff tools.json`, or `tenchi eval snapshot --diff
  evaluations.json` before replacing that snapshot, and declare the matching
  `[verify]` stage `true` in `tenchi.toml` in the same change as the module;
  `verify` rejects a composed boundary the policy omits and treats a baseline
  where the module did not exist as a first adoption. A missing historical
  snapshot for a module that did exist at the baseline is an error unless a
  human authorizes `--allow-missing-baseline`, or
  `--allow-missing-job-baseline`, `--allow-missing-tool-baseline`, or
  `--allow-missing-evaluation-baseline` with
  `verify`, once.
- After accepting snapshot changes, run `tenchi verify --base-ref <ref>` with a
  historical ref and retain its complete pass/fail receipt.
- Do not hand-edit generated files into a different application structure to
  avoid a doctor finding; fix the dependency or placement problem instead.
"""

_GITIGNORE = """\
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
.coverage
.coverage.*
*.log
*.db
*.db-shm
*.db-wal
"""

_MCP_JSON = """\
{
  "mcpServers": {
    "tenchi": {
      "command": "uv",
      "args": ["run", "tenchi", "mcp", "--root", "."]
    }
  }
}
"""

_SCHEMAS = """\
from pydantic import BaseModel, Field


class CreateTodo(BaseModel):
    title: str = Field(min_length=1)


class Todo(BaseModel):
    id: str
    title: str
    completed: bool
"""

_PORTS = """\
from typing import Protocol

from .schemas import Todo


class TodoRepository(Protocol):
    async def create(self, *, title: str) -> Todo: ...

    async def list(self) -> list[Todo]: ...
"""

_SHARED_ERRORS = """\
\"\"\"Application error definitions.

Declare errors here, raise them from use cases with AppError, and list them
on the contracts that are expected to return them.
\"\"\"

from tenchi.errors import ErrorDef

todo_not_found = ErrorDef(
    code="TODO_NOT_FOUND",
    status=404,
    message="Todo not found",
)
"""

_CONTRACTS = """\
from pydantic import BaseModel, Field
from tenchi.contracts import contract

from .schemas import CreateTodo, Todo


class CreatedTodoHeaders(BaseModel):
    location: str = Field(alias="Location")


create_todo_contract = contract(
    method="POST",
    path="/todos",
    request=CreateTodo,
    response=Todo,
    response_headers=CreatedTodoHeaders,
    status=201,
    request_examples={"create": CreateTodo(title="Buy milk")},
    response_examples={
        "created": Todo(id="todo_123", title="Buy milk", completed=False)
    },
)

list_todos_contract = contract(
    method="GET",
    path="/todos",
    response=list[Todo],
)
"""

_USE_CASE_CREATE = """\
from app.server.context import AppContext

from ..schemas import CreateTodo, Todo


async def create_todo(request: CreateTodo, context: AppContext) -> Todo:
    return await context.todos.create(title=request.title)
"""

_USE_CASE_LIST = """\
from app.server.context import AppContext

from ..schemas import Todo


async def list_todos(context: AppContext) -> list[Todo]:
    return await context.todos.list()
"""

_FEATURE_ROUTES = """\
from tenchi.routes import route, route_group

from .contracts import CreatedTodoHeaders, create_todo_contract, list_todos_contract
from .schemas import Todo
from .use_cases.create_todo import create_todo
from .use_cases.list_todos import list_todos


def create_todo_headers(todo: Todo) -> CreatedTodoHeaders:
    return CreatedTodoHeaders(Location=f"/todos/{todo.id}")


routes = route_group(
    route(
        create_todo_contract,
        create_todo,
        response_headers=create_todo_headers,
    ),
    route(list_todos_contract, list_todos),
)
"""

_FEATURE_TEST = """\
from app.features.todos.schemas import CreateTodo
from app.features.todos.use_cases.create_todo import create_todo
from app.infra.memory_todo_repository import MemoryTodoRepository
from app.server.context import AppContext


async def test_create_todo_persists_through_the_repository_port() -> None:
    context = AppContext(todos=MemoryTodoRepository())

    todo = await create_todo(CreateTodo(title="Buy milk"), context)

    assert todo.title == "Buy milk"
    assert todo.completed is False
"""

_MEMORY_REPOSITORY = """\
from uuid import uuid4

from app.features.todos.schemas import Todo


class MemoryTodoRepository:
    \"\"\"In-memory implementation of the ``TodoRepository`` port.\"\"\"

    def __init__(self) -> None:
        self._todos: dict[str, Todo] = {}

    async def create(self, *, title: str) -> Todo:
        todo = Todo(id=uuid4().hex, title=title, completed=False)
        self._todos[todo.id] = todo
        return todo

    async def list(self) -> list[Todo]:
        return list(self._todos.values())
"""

_SQLITE_REPOSITORY = """\
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import aiosqlite

from app.features.todos.schemas import Todo

_SCHEMA = \"\"\"
CREATE TABLE IF NOT EXISTS todos (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    completed INTEGER NOT NULL DEFAULT 0
)
\"\"\"


class SqliteTodoRepository:
    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def create(self, *, title: str) -> Todo:
        todo = Todo(id=uuid4().hex, title=title, completed=False)
        await self._connection.execute(
            "INSERT INTO todos (id, title, completed) VALUES (?, ?, ?)",
            (todo.id, todo.title, int(todo.completed)),
        )
        return todo

    async def list(self) -> list[Todo]:
        cursor = await self._connection.execute(
            "SELECT id, title, completed FROM todos ORDER BY rowid"
        )
        rows = await cursor.fetchall()
        return [_row_to_todo(row) for row in rows]


async def ensure_sqlite_todo_schema(database_path: str) -> None:
    async with aiosqlite.connect(database_path) as connection:
        await _configure_connection(connection)
        await connection.execute(_SCHEMA)
        await connection.commit()


@asynccontextmanager
async def open_sqlite_todo_repository(
    database_path: str,
) -> AsyncGenerator[SqliteTodoRepository]:
    async with aiosqlite.connect(database_path) as connection:
        await _configure_connection(connection)
        try:
            yield SqliteTodoRepository(connection)
            await connection.commit()
        except BaseException:
            await connection.rollback()
            raise


async def _configure_connection(connection: aiosqlite.Connection) -> None:
    await connection.execute("PRAGMA busy_timeout = 5000")


def _row_to_todo(row: Any) -> Todo:
    return Todo(id=row[0], title=row[1], completed=bool(row[2]))
"""

_PORT_WIRING = """\
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from app.features.todos.ports import TodoRepository

from .sqlite_todo_repository import (
    ensure_sqlite_todo_schema,
    open_sqlite_todo_repository,
)


async def ensure_schema(database_path: str) -> None:
    await ensure_sqlite_todo_schema(database_path)


@asynccontextmanager
async def open_todo_repository(
    database_path: str,
) -> AsyncGenerator[TodoRepository]:
    async with open_sqlite_todo_repository(database_path) as repository:
        yield repository
"""

_CONTEXT = """\
from dataclasses import dataclass

from app.features.todos.ports import TodoRepository


@dataclass(frozen=True, slots=True)
class AppContext:
    todos: TodoRepository
"""

_SERVER_ROUTES = """\
from tenchi.health import health_route
from tenchi.openapi import openapi_route, swagger_ui_route
from tenchi.routes import route_group

from app.features.todos.routes import routes as todo_routes

OPENAPI_TITLE = "__APP_NAME__"
OPENAPI_VERSION = "0.1.0"
OPENAPI_DESCRIPTION: str | None = None

api_routes = route_group(todo_routes)

routes = route_group(
    api_routes,
    openapi_route(
        api_routes,
        title=OPENAPI_TITLE,
        version=OPENAPI_VERSION,
        description=OPENAPI_DESCRIPTION,
    ),
    swagger_ui_route(title=f"{OPENAPI_TITLE} API"),
    health_route(),
)
"""

_SERVER_RUNTIME = """\
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from app.infra.port_wiring import ensure_schema, open_todo_repository
from app.server.context import AppContext

DATABASE_PATH = os.environ.get(
    "__APP_ENV_PREFIX___DATABASE",
    "__APP_NAME__.db",
)


def create_lifespan(
    database_path: str,
) -> Callable[[], AbstractAsyncContextManager[str]]:
    @asynccontextmanager
    async def lifespan() -> AsyncGenerator[str]:
        await ensure_schema(database_path)
        yield database_path

    return lifespan


@asynccontextmanager
async def create_context(database_path: str) -> AsyncGenerator[AppContext]:
    async with open_todo_repository(database_path) as todos:
        yield AppContext(todos=todos)
"""

_SERVER_APP = """\
\"\"\"Server composition: concrete wiring and the ASGI application.

Run locally with:

    uv run tenchi dev
\"\"\"

from starlette.applications import Starlette
from tenchi.server import create_app

from app.server.routes import routes
from app.server.runtime import DATABASE_PATH, create_context, create_lifespan


def build_app(database_path: str = DATABASE_PATH) -> Starlette:
    return create_app(
        routes=routes,
        context_factory=create_context,
        lifespan=create_lifespan(database_path),
    )


app = build_app()
"""

_SERVER_TASKS = """\
from tenchi.tasks import create_task_runner, task_group

from app.server.runtime import DATABASE_PATH, create_context, create_lifespan

# Import feature task groups here as operational capabilities are added.
tasks = task_group()

runner = create_task_runner(
    tasks=tasks,
    context_factory=create_context,
    lifespan=create_lifespan(DATABASE_PATH),
)
"""

_SERVER_JOBS = """\
from tenchi.jobs import job_group

# Bind feature job declarations to consumer use cases here.
jobs = job_group()
"""

_SERVER_TOOLS = """\
from tenchi.tools import tool_group

# Import feature tool groups here as machine-facing capabilities are added.
tools = tool_group()
"""

_SERVER_EVALUATIONS = """\
from tenchi.evaluations import create_evaluation_runner, evaluation_group

from app.features.todos.evaluations import evaluations as todo_evaluations
from app.server.runtime import DATABASE_PATH, create_context, create_lifespan

evaluations = evaluation_group(todo_evaluations)

runner = create_evaluation_runner(
    evaluations=evaluations,
    context_factory=create_context,
    lifespan=create_lifespan(DATABASE_PATH),
)
"""

_SERVER_PREFLIGHT = """\
from tenchi.preflight import preflight_group

# Add read-only, zero-argument async observations for deployment dependencies.
checks = preflight_group()
"""

_HTTP_TEST = """\
from pathlib import Path

import pytest
from tenchi.testing import open_client, open_http

from app.features.todos.contracts import create_todo_contract
from app.features.todos.schemas import CreateTodo
from app.infra.port_wiring import ensure_schema, open_todo_repository
from app.server.asgi import build_app


async def test_create_and_list_todos_across_a_restart(tmp_path: Path) -> None:
    database_path = str(tmp_path / "todos.db")
    async with open_client(build_app(database_path)) as client:
        created = await client.call_with_response(
            create_todo_contract,
            request=CreateTodo(title="Buy milk"),
        )

    assert created.headers.location == f"/todos/{created.body.id}"

    async with open_http(build_app(database_path)) as http:
        listed = await http.get("/todos")

    assert listed.status_code == 200
    assert listed.json() == [created.body.model_dump()]


async def test_service_routes_are_available(tmp_path: Path) -> None:
    async with open_http(build_app(str(tmp_path / "todos.db"))) as http:
        health = await http.get("/health")
        openapi = await http.get("/openapi.json")
        docs = await http.get("/docs")

    assert health.status_code == 200
    assert openapi.status_code == 200
    assert docs.headers["content-type"] == "text/html; charset=utf-8"


async def test_failed_repository_scope_rolls_back(tmp_path: Path) -> None:
    database_path = str(tmp_path / "todos.db")
    await ensure_schema(database_path)

    with pytest.raises(RuntimeError, match="abort request"):
        async with open_todo_repository(database_path) as todos:
            await todos.create(title="Do not persist")
            raise RuntimeError("abort request")

    async with open_todo_repository(database_path) as todos:
        assert await todos.list() == []
"""

_OPENAPI_TEST = """\
from tenchi.cli import main


def test_openapi_snapshot_is_current() -> None:
    assert main(["openapi", "--check", "openapi.json"]) == 0
"""

_TOOLS_TEST = """\
from tenchi.cli import main


def test_tool_snapshot_is_current() -> None:
    assert main(["tools", "--check", "tools.json"]) == 0
"""

_JOBS_TEST = """\
from tenchi.cli import main


def test_job_snapshot_is_current() -> None:
    assert main(["jobs", "--check", "jobs.json"]) == 0
"""

_EVALUATIONS_TEST = """\
from tenchi.cli import main


def test_evaluation_snapshot_is_current() -> None:
    assert main(["eval", "snapshot", "--check", "evaluations.json"]) == 0
"""

_CI_WORKFLOW = """\
name: CI

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v5
        with:
          python-version: "3.12"
      - run: uv sync
      - name: Verify source, architecture, and compatibility
        env:
          EVENT_NAME: ${{ github.event_name }}
          BASE_SHA: ${{ github.event_name == 'pull_request' && github.event.pull_request.base.sha || github.event.before }}
        run: |
          if [ "$EVENT_NAME" = "push" ] && [ "$BASE_SHA" = "0000000000000000000000000000000000000000" ]; then
            echo "Initial push: no historical baseline; running local checks only."
            uv run tenchi check
          else
            test -n "$BASE_SHA"
            if ! git cat-file -e "${BASE_SHA}^{commit}" 2>/dev/null; then
              git fetch --no-tags origin "$BASE_SHA"
            fi
            uv run tenchi verify --base-ref "$BASE_SHA"
          fi
"""

_TOOLS_SNAPSHOT = """\
{
  "schema_version": 1,
  "tools": []
}
"""

_JOBS_SNAPSHOT = """\
{
  "jobs": [],
  "schema_version": 1
}
"""

_EVALUATIONS_SNAPSHOT = """\
{
  "evaluations": [],
  "schema_version": 1
}
"""

_OPENAPI_SNAPSHOT = """\
{
  "components": {
    "schemas": {
      "ErrorResponse": {
        "properties": {
          "code": {
            "type": "string"
          },
          "details": {},
          "message": {
            "type": "string"
          },
          "request_id": {
            "type": "string"
          }
        },
        "required": [
          "code",
          "message"
        ],
        "title": "ErrorResponse",
        "type": "object"
      },
      "Todo": {
        "properties": {
          "completed": {
            "title": "Completed",
            "type": "boolean"
          },
          "id": {
            "title": "Id",
            "type": "string"
          },
          "title": {
            "title": "Title",
            "type": "string"
          }
        },
        "required": [
          "id",
          "title",
          "completed"
        ],
        "title": "Todo",
        "type": "object"
      }
    }
  },
  "info": {
    "title": "__APP_NAME__",
    "version": "0.1.0"
  },
  "openapi": "3.1.0",
  "paths": {
    "/todos": {
      "get": {
        "operationId": "list_todos",
        "responses": {
          "200": {
            "content": {
              "application/json": {
                "schema": {
                  "items": {
                    "$ref": "#/components/schemas/Todo"
                  },
                  "type": "array"
                }
              }
            },
            "description": "Successful response"
          },
          "500": {
            "content": {
              "application/json": {
                "schema": {
                  "allOf": [
                    {
                      "$ref": "#/components/schemas/ErrorResponse"
                    },
                    {
                      "properties": {
                        "code": {
                          "enum": [
                            "INTERNAL_SERVER_ERROR"
                          ],
                          "type": "string"
                        }
                      },
                      "type": "object"
                    }
                  ]
                }
              }
            },
            "description": "INTERNAL_SERVER_ERROR: Internal server error",
            "headers": {
              "x-tenchi-error-source": {
                "description": "Error source.",
                "required": true,
                "schema": {
                  "enum": [
                    "framework"
                  ],
                  "type": "string"
                }
              }
            }
          }
        }
      },
      "post": {
        "operationId": "create_todo",
        "requestBody": {
          "content": {
            "application/json": {
              "examples": {
                "create": {
                  "value": {
                    "title": "Buy milk"
                  }
                }
              },
              "schema": {
                "properties": {
                  "title": {
                    "minLength": 1,
                    "title": "Title",
                    "type": "string"
                  }
                },
                "required": [
                  "title"
                ],
                "title": "CreateTodo",
                "type": "object"
              }
            }
          },
          "required": true
        },
        "responses": {
          "201": {
            "content": {
              "application/json": {
                "examples": {
                  "created": {
                    "value": {
                      "completed": false,
                      "id": "todo_123",
                      "title": "Buy milk"
                    }
                  }
                },
                "schema": {
                  "properties": {
                    "completed": {
                      "title": "Completed",
                      "type": "boolean"
                    },
                    "id": {
                      "title": "Id",
                      "type": "string"
                    },
                    "title": {
                      "title": "Title",
                      "type": "string"
                    }
                  },
                  "required": [
                    "id",
                    "title",
                    "completed"
                  ],
                  "title": "Todo",
                  "type": "object"
                }
              }
            },
            "description": "Successful response",
            "headers": {
              "Location": {
                "required": true,
                "schema": {
                  "title": "Location",
                  "type": "string"
                }
              }
            }
          },
          "413": {
            "content": {
              "application/json": {
                "schema": {
                  "allOf": [
                    {
                      "$ref": "#/components/schemas/ErrorResponse"
                    },
                    {
                      "properties": {
                        "code": {
                          "enum": [
                            "REQUEST_TOO_LARGE"
                          ],
                          "type": "string"
                        }
                      },
                      "type": "object"
                    }
                  ]
                }
              }
            },
            "description": "REQUEST_TOO_LARGE: Request body too large",
            "headers": {
              "x-tenchi-error-source": {
                "description": "Error source.",
                "required": true,
                "schema": {
                  "enum": [
                    "framework"
                  ],
                  "type": "string"
                }
              }
            }
          },
          "415": {
            "content": {
              "application/json": {
                "schema": {
                  "allOf": [
                    {
                      "$ref": "#/components/schemas/ErrorResponse"
                    },
                    {
                      "properties": {
                        "code": {
                          "enum": [
                            "UNSUPPORTED_MEDIA_TYPE"
                          ],
                          "type": "string"
                        }
                      },
                      "type": "object"
                    }
                  ]
                }
              }
            },
            "description": "UNSUPPORTED_MEDIA_TYPE: Request media type does not match the contract",
            "headers": {
              "x-tenchi-error-source": {
                "description": "Error source.",
                "required": true,
                "schema": {
                  "enum": [
                    "framework"
                  ],
                  "type": "string"
                }
              }
            }
          },
          "422": {
            "content": {
              "application/json": {
                "schema": {
                  "allOf": [
                    {
                      "$ref": "#/components/schemas/ErrorResponse"
                    },
                    {
                      "properties": {
                        "code": {
                          "enum": [
                            "VALIDATION_ERROR"
                          ],
                          "type": "string"
                        }
                      },
                      "type": "object"
                    }
                  ]
                }
              }
            },
            "description": "VALIDATION_ERROR: Request validation failed",
            "headers": {
              "x-tenchi-error-source": {
                "description": "Error source.",
                "required": true,
                "schema": {
                  "enum": [
                    "framework"
                  ],
                  "type": "string"
                }
              }
            }
          },
          "500": {
            "content": {
              "application/json": {
                "schema": {
                  "allOf": [
                    {
                      "$ref": "#/components/schemas/ErrorResponse"
                    },
                    {
                      "properties": {
                        "code": {
                          "enum": [
                            "INTERNAL_SERVER_ERROR"
                          ],
                          "type": "string"
                        }
                      },
                      "type": "object"
                    }
                  ]
                }
              }
            },
            "description": "INTERNAL_SERVER_ERROR: Internal server error",
            "headers": {
              "x-tenchi-error-source": {
                "description": "Error source.",
                "required": true,
                "schema": {
                  "enum": [
                    "framework"
                  ],
                  "type": "string"
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

_CORE_FILES: dict[str, str] = {
    "pyproject.toml": _PYPROJECT,
    "tenchi.toml": _VERIFICATION_POLICY,
    "README.md": _README,
    "AGENTS.md": _AGENTS,
    ".mcp.json": _MCP_JSON,
    ".gitignore": _GITIGNORE,
    ".github/workflows/ci.yml": _CI_WORKFLOW,
    "openapi.json": _OPENAPI_SNAPSHOT,
    "app/__init__.py": "",
    "app/features/__init__.py": "",
    "app/features/todos/__init__.py": "",
    "app/features/todos/contracts.py": _CONTRACTS,
    "app/features/todos/ports.py": _PORTS,
    "app/features/todos/routes.py": _FEATURE_ROUTES,
    "app/features/todos/schemas.py": _SCHEMAS,
    "app/features/todos/tests/__init__.py": "",
    "app/features/todos/tests/test_create_todo.py": _FEATURE_TEST,
    "app/features/todos/use_cases/__init__.py": "",
    "app/features/todos/use_cases/create_todo.py": _USE_CASE_CREATE,
    "app/features/todos/use_cases/list_todos.py": _USE_CASE_LIST,
    "app/infra/__init__.py": "",
    "app/infra/memory_todo_repository.py": _MEMORY_REPOSITORY,
    "app/infra/port_wiring.py": _PORT_WIRING,
    "app/infra/sqlite_todo_repository.py": _SQLITE_REPOSITORY,
    "app/server/__init__.py": "",
    "app/server/asgi.py": _SERVER_APP,
    "app/server/context.py": _CONTEXT,
    "app/server/routes.py": _SERVER_ROUTES,
    "app/server/runtime.py": _SERVER_RUNTIME,
    "app/shared/__init__.py": "",
    "app/shared/errors.py": _SHARED_ERRORS,
    "tests/test_http.py": _HTTP_TEST,
    "tests/test_openapi_snapshot.py": _OPENAPI_TEST,
}


# New and existing apps use the same files. Only new apps render the policy.
_CAPABILITY_FILES: dict[str, dict[str, str]] = {
    "jobs": {
        "app/server/jobs.py": _SERVER_JOBS,
        "jobs.json": _JOBS_SNAPSHOT,
        "tests/test_job_snapshot.py": _JOBS_TEST,
    },
    "tools": {
        "app/server/tools.py": _SERVER_TOOLS,
        "tools.json": _TOOLS_SNAPSHOT,
        "tests/test_tool_snapshot.py": _TOOLS_TEST,
    },
}
ADOPTABLE_CAPABILITIES = tuple(_CAPABILITY_FILES)

_FULL_FILES: dict[str, str] = {
    **_CAPABILITY_FILES["jobs"],
    **_CAPABILITY_FILES["tools"],
    "tenchi.toml": _VERIFICATION_POLICY
    + "jobs = true\ntools = true\nevaluations = true\n",
    "evaluations.json": _EVALUATIONS_SNAPSHOT,
    "app/features/todos/evaluations.py": (
        '"""Application-owned evaluations for the todos feature."""\n\n'
        "from tenchi.evaluations import evaluation_group\n\n"
        "evaluations = evaluation_group()\n"
    ),
    "app/server/evaluations.py": _SERVER_EVALUATIONS,
    "app/server/preflight.py": _SERVER_PREFLIGHT,
    "app/server/tasks.py": _SERVER_TASKS,
    "tests/test_evaluation_snapshot.py": _EVALUATIONS_TEST,
}

# Optional feature files keyed by the server composition module that binds
# them. ``make feature`` emits only explicitly selected capabilities.
OPTIONAL_CAPABILITIES: tuple[FeatureCapability, ...] = tuple(
    OPTIONAL_CAPABILITY_TARGETS
)


def present_capabilities(root: Path) -> dict[str, Path]:
    """Map each optional capability whose server module exists to that module.

    The path is project-relative and names the file that actually exists, a
    module file or a package initializer, so generators can point at it.
    """
    present: dict[str, Path] = {}
    for name, target in OPTIONAL_CAPABILITY_TARGETS.items():
        path = present_module_path(root, target)
        if path is not None:
            present[name] = path
    return present


def app_files(
    app_name: str, *, full: bool = False, capabilities: Iterable[str] = ()
) -> dict[str, str]:
    """Return the scaffold as a mapping of relative path to file content.

    The default layout composes routes, a context, and an ASGI application.
    ``full=True`` adds the composition module, snapshot, snapshot test, and
    ``tenchi.toml`` stage for every optional capability. Otherwise only the
    explicitly selected jobs and tools groups get those files and stages.
    """
    selected = set(capabilities)
    if full and selected:
        raise ValueError("choose --full or individual application capabilities")
    unknown = selected.difference(ADOPTABLE_CAPABILITIES)
    if unknown:
        raise ValueError(f"unsupported application capabilities: {sorted(unknown)}")
    files = dict(_CORE_FILES)
    if full:
        files.update(_FULL_FILES)
    for name in ADOPTABLE_CAPABILITIES:
        if name in selected:
            files.update(capability_files(name))
            files["tenchi.toml"] += f"{name} = true\n"
    return {
        path: content.replace("__APP_NAME__", app_name)
        .replace("__APP_ENV_PREFIX__", app_name.upper())
        .replace(
            "__UNSUPPORTED_MEDIA_TYPE_DESCRIPTION__",
            "UNSUPPORTED_MEDIA_TYPE: Request media type does not match the contract",
        )
        for path, content in files.items()
    }


_MAKE_FEATURE_ROUTES = '''\
"""Routes for the __FEATURE__ feature.

Bind contracts to use cases with route(contract, use_case), then compose
this group in app/server/routes.py. Boundary and return annotations must
exactly match the contract types.
"""

from tenchi.routes import route_group

routes = route_group()
'''

_MAKE_FEATURE_TASKS = '''\
"""Operational tasks for the __FEATURE__ feature.

Bind selected use cases with task(name, use_case), then compose this group
in app/server/tasks.py.
"""

from tenchi.tasks import task_group

tasks = task_group()
'''

_MAKE_FEATURE_JOBS = '''\
"""Background-job messages owned by the __FEATURE__ feature.

Declare stable messages with job(name, request=..., result=...). Producers
serialize them with job_message(). Serialization must preserve the validated
input value. app/server/jobs.py binds consumer use cases.
"""
'''

_MAKE_FEATURE_TOOLS = '''\
"""Machine-facing tools for the __FEATURE__ feature.

Bind selected use cases with tool_handler(declaration, use_case), then compose
this group in app/server/tools.py. Direct callers catch ToolInputError for
invalid input before the application opens resources.
"""

from tenchi.tools import tool_group

tools = tool_group()
'''

_MAKE_FEATURE_EVALUATIONS = '''\
"""Application-owned evaluations for the __FEATURE__ feature.

Declare typed cases and evaluators with evaluation(), then compose this group
in app/server/evaluations.py. Evaluator results contain scores and usage only;
case inputs and generated outputs never cross Tenchi's result boundary.
"""

from tenchi.evaluations import evaluation_group

evaluations = evaluation_group()
'''


_OPTIONAL_FEATURE_FILES: dict[str, str] = {
    "tasks": _MAKE_FEATURE_TASKS,
    "jobs": _MAKE_FEATURE_JOBS,
    "tools": _MAKE_FEATURE_TOOLS,
    "evaluations": _MAKE_FEATURE_EVALUATIONS,
}


def feature_files(
    feature: str,
    *,
    capabilities: Iterable[str] = (),
) -> dict[str, str]:
    """Return a feature skeleton, relative to ``app/features/<feature>/``.

    *capabilities* names the optional modules to include (see
    ``OPTIONAL_CAPABILITIES``). Selection is explicit, independent of which
    capabilities other features or server composition modules already use.
    """
    files = {
        "__init__.py": "",
        "schemas.py": f'"""Pydantic models for the {feature} feature."""\n',
        "ports.py": (
            f'"""Dependency protocols the {feature} feature needs, '
            'implemented in app/infra/."""\n'
        ),
        "contracts.py": f'"""HTTP contracts for the {feature} feature."""\n',
        "policy.py": (
            f'"""Authorization rules for the {feature} feature.\n'
            "\n"
            "An ability lives in the feature that owns the subject it\n"
            "inspects. Policies take their subjects as arguments and raise\n"
            'AppError; use cases fetch, then ask.\n"""\n'
        ),
        "routes.py": _MAKE_FEATURE_ROUTES.replace("__FEATURE__", feature),
    }
    selected = frozenset(capabilities)
    unknown = selected - set(OPTIONAL_CAPABILITIES)
    if unknown:
        raise ValueError(f"unknown feature capabilities: {sorted(unknown)}")
    for name in OPTIONAL_CAPABILITIES:
        if name in selected:
            files[f"{name}.py"] = _OPTIONAL_FEATURE_FILES[name].replace(
                "__FEATURE__", feature
            )
    files["use_cases/__init__.py"] = ""
    files["tests/__init__.py"] = ""
    return files


def capability_files(name: str) -> dict[str, str]:
    """Use the same composition and evidence files as the full starter."""
    if name not in ADOPTABLE_CAPABILITIES:
        raise ValueError(f"unsupported application capability: {name!r}")
    return _CAPABILITY_FILES[name].copy()


_USE_CASE = """\
from app.server.context import AppContext


async def __NAME__(context: AppContext) -> None:
    raise NotImplementedError
"""

_USE_CASE_TEST = """\
import pytest

pytestmark = pytest.mark.skip(reason="TODO: implement __NAME__")


async def test___NAME__() -> None:
    raise NotImplementedError
"""


def use_case_files(feature: str, name: str) -> dict[str, str]:
    """Return a use-case stub and test, relative to the feature directory."""
    substitutions = {"__FEATURE__": feature, "__NAME__": name}
    files = {
        f"use_cases/{name}.py": _USE_CASE,
        f"tests/test_{name}.py": _USE_CASE_TEST,
    }
    rendered: dict[str, str] = {}
    for path, content in files.items():
        for marker, value in substitutions.items():
            content = content.replace(marker, value)
        rendered[path] = content
    return rendered
