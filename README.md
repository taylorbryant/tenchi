# Tenchi

A Python framework for building APIs with typed contracts and plain async functions.

The starter includes `AGENTS.md` and [MCP configuration](https://tenchi.io/mcp). You and your [coding agent](https://tenchi.io/agents) can inspect a feature, preview new files and run the same checks.

[Quickstart](https://tenchi.io/getting-started) · [Core concepts](https://tenchi.io/concepts) · [CLI](https://tenchi.io/cli) · [Python API](https://tenchi.io/reference)

## Run the starter

Use Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```shell
uvx tenchi new my_app
cd my_app
uv sync
uv run tenchi dev
```

Open [Swagger UI](http://127.0.0.1:8000/docs) or create a todo in another terminal.

```shell
curl -i http://127.0.0.1:8000/todos \
  -H 'Content-Type: application/json' \
  -d '{"title":"Buy milk"}'
```

Expect `201 Created`. Restart the server and call `GET /todos` to read the record from SQLite.

## How an endpoint works

A contract describes the HTTP request and response. A route connects it to a use case.

```python
from tenchi.contracts import contract
from tenchi.routes import route

hello = contract(method="GET", path="/hello", response=str)


async def greet(context: object) -> str:
    return "Hello, world!"


hello_route = route(hello, greet)
```

Tenchi checks the signature when the route is bound. The same contract drives validation, [OpenAPI](https://tenchi.io/openapi) and the [Python client](https://tenchi.io/client).

For a feature with storage, pass a repository through the context. Use a memory adapter in tests and a database adapter in the server. [Add an endpoint](https://tenchi.io/build-a-feature) and [secure it](https://tenchi.io/secure-todos), or [build a private bookmarks API](https://tenchi.io/new-feature).

## Change a feature

From the app root, inspect the code, preview new files and run project checks.

```shell
uv run tenchi map --feature todos
uv run tenchi map --impact port:todos.TodoRepository
uv run tenchi make feature notes --dry-run
uv run tenchi check
```

Add `--json` to these commands for structured results.

Before accepting a changed snapshot, review the compatibility report. Use a Git ref from before your edits.

```shell
uv run tenchi openapi --diff openapi.json
uv run tenchi verify --base-ref origin/main
```

`verify` reports configured checks, architecture and compatibility against that commit. Review the code and test assertions to decide whether the change meets the requirement. [Troubleshoot a failing step](https://tenchi.io/troubleshooting).

## Add optional capabilities

Use `--with jobs` or `--with tools` on `tenchi new` to include server setup, or `--full` for all optional modules. In an existing project, preview `tenchi make capability jobs --dry-run` or `tenchi make capability tools --dry-run`. Follow the wiring instructions and add the matching `[verify]` entry to `tenchi.toml`.

Feature files are a separate choice. For example, `tenchi make feature invoices --with jobs` creates a feature with a job declaration module. See [jobs](https://tenchi.io/jobs), [tools](https://tenchi.io/tools) and [evaluations](https://tenchi.io/evaluations).

## Releases and development

Tenchi is pre-1.0. Read the [upgrade guide](https://tenchi.io/stability) before changing minor versions.

Contributors can start with [AGENTS.md](AGENTS.md) and [PRODUCT.md](PRODUCT.md).

```shell
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

For the documentation site, run `bun install` and `bun run check` from `docs/`.

[MIT License](https://github.com/taylorbryant/tenchi/blob/main/LICENSE)
