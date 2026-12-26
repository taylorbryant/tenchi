# Tenchi

Tenchi is a Python framework for building APIs. You describe each endpoint once, and Tenchi uses that description to validate requests, generate OpenAPI docs and give you a typed Python client. The code behind an endpoint is a plain async function, so you can call it from a test or a background worker without starting a server.

Every project also comes with commands that show how a feature fits together and check a change before you merge it. They work the same way for you and for a [coding agent](https://tenchi.io/agents).

[Quickstart](https://tenchi.io/getting-started) · [Core concepts](https://tenchi.io/concepts) · [CLI](https://tenchi.io/cli) · [Python API](https://tenchi.io/reference)

## Run the starter

You'll need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```shell
uvx tenchi new my_app
cd my_app
uv sync
uv run tenchi dev
```

This creates a working todos API that saves to SQLite. Open [Swagger UI](http://127.0.0.1:8000/docs) to try it in your browser, or create a todo from another terminal.

```shell
curl -i http://127.0.0.1:8000/todos \
  -H 'Content-Type: application/json' \
  -d '{"title":"Buy milk"}'
```

You should get `201 Created` with the new todo. If you restart the server and call `GET /todos`, it's still there.

## How an endpoint works

A contract describes one endpoint: its URL, what callers can send and what they get back. A route connects it to the function that does the work.

```python
from tenchi.contracts import contract
from tenchi.routes import route

hello = contract(method="GET", path="/hello", response=str)


async def greet(context: object) -> str:
    return "Hello, world!"


hello_route = route(hello, greet)
```

Tenchi compares the function's signature with the contract when you create the route, so a mistake shows up as your app starts. The same contract validates requests and responses, produces your [OpenAPI document](https://tenchi.io/openapi) and works with the [Python client](https://tenchi.io/client).

A function that needs a database gets it through its context, behind an interface that your app defines. Your server passes in the real database and your tests can pass in one that lives in memory. The tutorials show how, starting with [adding an endpoint](https://tenchi.io/build-a-feature) to the starter. After that you can [make it private](https://tenchi.io/secure-todos) or [build a new feature](https://tenchi.io/new-feature) from scratch.

## Work on a feature

These commands help you find your way around and check your work. Run them from the project's root folder.

```shell
uv run tenchi map --feature todos
uv run tenchi map --impact port:todos.TodoRepository
uv run tenchi make feature notes --dry-run
uv run tenchi check
```

- `map` lists the parts of a feature and what depends on them.
- `make` creates files for a new feature. With `--dry-run`, it only shows you which ones.
- `check` runs formatting, types, tests and the rest of the project's checks.

Add `--json` for output that a script or an agent can read. The starter also has an `AGENTS.md` file and [MCP settings](https://tenchi.io/mcp), so coding agents can use the same commands.

## Find breaking changes

Each project keeps a copy of its OpenAPI document in Git. When you change a contract, compare the two before you save a new copy. When you're finished, compare your work with a commit from before you started.

```shell
uv run tenchi openapi --diff openapi.json
uv run tenchi verify --base-ref origin/main
```

Both tell you if existing callers would break. `verify` also runs every check. They can't tell you whether the change does what it should, so review the code and the tests as well. [Checking and verifying changes](https://tenchi.io/verification) explains how it works.

## Add more when you need it

A new project only has what an API needs. You can add these later:

- [Background jobs](https://tenchi.io/jobs) for work that happens after a request
- [Operational tasks](https://tenchi.io/tasks) for repairs and backfills
- [Application tools](https://tenchi.io/tools) that AI agents can call
- [Evaluations](https://tenchi.io/evaluations) that score a model's answers

To include jobs or tools from the start, add `--with jobs` or `--with tools` to `tenchi new`, or use `--full` for everything. The [CLI reference](https://tenchi.io/cli) shows how to add them to an existing project.

## Upgrading

Tenchi hasn't reached 1.0, so a minor release can change its API. Read the [upgrade guide](https://tenchi.io/stability) before you move to a new one.

## Contributing

Start with [AGENTS.md](AGENTS.md) for how the code is organized and [PRODUCT.md](PRODUCT.md) for where the project is heading. Then run the checks.

```shell
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

To work on the documentation site, run `bun install` and `bun run check` from `docs/`.

[MIT License](https://github.com/taylorbryant/tenchi/blob/main/LICENSE)
