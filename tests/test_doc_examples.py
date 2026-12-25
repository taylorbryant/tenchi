"""Execute related documentation snippets together in isolated applications."""

import re
import subprocess
import sys
from pathlib import Path
from textwrap import indent

from tenchi.scaffold import app_files

CONTENT = Path(__file__).parents[1] / "docs" / "content"
TASKBOARD = Path(__file__).parents[1] / "examples" / "taskboard"


def _block(page: str, contains: str) -> str:
    blocks = re.findall(
        r"^```python\n(.*?)^```$",
        (CONTENT / f"{page}.mdx").read_text(),
        re.MULTILINE | re.DOTALL,
    )
    matches = [block for block in blocks if contains in block]
    assert len(matches) == 1, (page, contains, len(matches))
    return matches[0]


def _write(root: Path, relative: str, source: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")


def _app(root: Path) -> None:
    for relative, source in app_files("docs_example").items():
        _write(root, relative, source)
    for relative, page, marker in (
        ("features/todos/schemas.py", "contracts", "class CreateTodo("),
        ("features/todos/contracts.py", "contracts", "create_todo_contract ="),
        ("features/todos/routes.py", "server", "def create_todo_headers("),
        (
            "features/todos/use_cases/create_todo.py",
            "application",
            "async def create_todo(",
        ),
        (
            "infra/memory_todo_repository.py",
            "application",
            "class MemoryTodoRepository:",
        ),
    ):
        _write(root, f"app/{relative}", _block(page, marker))


def _run(root: Path, source: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", source],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _run_taskboard(root: Path, source: str) -> None:
    # Use the example's real policies and adapters with an isolated database.
    _run(root, f"import sys\nsys.path.insert(0, {str(TASKBOARD)!r})\n" + source)


def test_core_guides_compose_and_serve_the_same_models(tmp_path: Path) -> None:
    _app(tmp_path)
    _run(
        tmp_path,
        """
import asyncio
from tenchi.openapi import openapi_schema
from tenchi.server import create_app
from tenchi.testing import open_client
from app.features.todos.contracts import create_todo_contract
from app.features.todos.routes import routes
from app.features.todos.schemas import CreateTodo
from app.infra.memory_todo_repository import MemoryTodoRepository
from app.server.context import AppContext
from tenchi.scaffold import app_files

starter = {}
exec(app_files("docs_example")["app/features/todos/schemas.py"], starter)
assert CreateTodo.model_json_schema() == starter["CreateTodo"].model_json_schema()

async def main():
    context = AppContext(todos=MemoryTodoRepository())
    app = create_app(routes=routes, context_factory=lambda: context)
    async with open_client(app) as client:
        response = await client.call_with_response(
            create_todo_contract, request=CreateTodo(title="Read the docs")
        )
    assert response.http_response.status_code == 201
    assert response.headers.location == f"/todos/{response.body.id}"
    assert await context.todos.get(response.body.id) == response.body
    schema = openapi_schema(routes, title="Docs", version="1.0.0")
    headers = schema["paths"]["/todos"]["post"]["responses"]["201"]["headers"]
    assert "Location" in headers

asyncio.run(main())
""",
    )


def test_read_contract_binds_and_retries_with_the_required_header(
    tmp_path: Path,
) -> None:
    _app(tmp_path)
    for filename, marker in (
        ("schemas.py", "class GetTodoParams("),
        ("contracts.py", "get_todo_contract ="),
    ):
        path = tmp_path / "app/features/todos" / filename
        path.write_text(path.read_text() + "\n\n" + _block("contracts", marker))
    _run(
        tmp_path,
        """
import asyncio
import httpx
from tenchi import AppError, create_app, route, route_group
from tenchi.testing import open_http
from app.infra.memory_todo_repository import MemoryTodoRepository
from app.server.context import AppContext
from app.shared.errors import todo_not_found
"""
        + _block("client", "async def fetch_todo(")
        + _block("errors", "async def get_todo(")
        + """
async def main():
    repository = MemoryTodoRepository()
    saved = await repository.create(title="Read the docs")
    app = create_app(
        routes=route_group(route(get_todo_contract, get_todo)),
        context_factory=lambda: AppContext(todos=repository),
    )
    attempts = []
    async with open_http(app) as http:
        async def respond(request):
            attempts.append(request.headers["X-API-Version"])
            if len(attempts) == 1:
                return httpx.Response(503)
            return await http.send(request)

        async with Client(transport=httpx.MockTransport(respond)) as client:
            assert await fetch_todo(client, saved.id) == saved
            assert attempts == ["1", "1"]
        missing = await http.get("/todos/missing", headers={"X-API-Version": "1"})
        assert missing.status_code == 404
        assert missing.json()["code"] == "TODO_NOT_FOUND"

asyncio.run(main())
""",
    )


def test_response_guide_binds_path_inputs_and_selects_status(tmp_path: Path) -> None:
    _app(tmp_path)
    _write(
        tmp_path,
        "app/features/todos/routes.py",
        _block("responses", "class PutTodoResult:"),
    )
    _run(
        tmp_path,
        """
from app.features.todos.routes import (
    PutTodoParams, PutTodoResult, present_put, put_todo_route,
)
from app.features.todos.schemas import Todo

assert put_todo_route.contract.params is PutTodoParams
assert put_todo_route.call_kwargs == ("params", "request", "context")
todo = Todo(id="example", title="Read the docs", completed=False)
assert present_put(PutTodoResult(todo=todo, created=True)).definition.status == 201
assert present_put(PutTodoResult(todo=todo, created=False)).definition.status == 200
""",
    )


def test_idempotency_guide_client_sends_its_header_model(tmp_path: Path) -> None:
    declaration = _block("idempotency", "class CreateTaskHeaders(")
    client = _block("idempotency", "headers = CreateTaskHeaders(")
    _run_taskboard(
        tmp_path,
        "CreateTask = str\nTask = str\n"
        + declaration
        + """
import asyncio
import httpx
from tenchi.client import Client

async def main():
    def respond(outbound):
        assert outbound.headers["idempotency-key"] == key
        return httpx.Response(201, json="created")
    async with Client(transport=httpx.MockTransport(respond)) as client:
        request = "example"
"""
        + indent(client, "        ")
        + '\n        assert task == "created"\n\nasyncio.run(main())\n',
    )


def test_idempotency_guide_declares_authorization_failures(tmp_path: Path) -> None:
    _run_taskboard(
        tmp_path,
        """
import asyncio
from dataclasses import replace
from tenchi import create_app, route, route_group
from tenchi.testing import open_http
from app.features.projects.policy import ensure_can_write_project
from app.features.tasks.schemas import CreateTask, Task
from app.server.context import AppContext
from app.server.runtime import create_context, create_lifespan
from app.shared.users import User, owner_scope, require_user
"""
        + _block("idempotency", "class CreateTaskHeaders(")
        + _block("idempotency", "async def create_task(")
        + """
async def main():
    alice = User(id="alice", name="Alice")
    bob = User(id="bob", name="Bob")
    async def identify(info, context):
        return replace(context, user=caller)

    app = create_app(
        routes=route_group(route(create_task_contract, create_task)),
        context_factory=create_context,
        lifespan=create_lifespan("tasks.db"),
        hooks=(identify,),
    )
    async with open_http(app) as http:
        async with create_context("tasks.db") as context:
            project = await context.projects.create(
                name="Private", owner=owner_scope(alice)
            )
        for caller, project_id, status, code in [
            (None, project.id, 401, "UNAUTHORIZED"),
            (bob, project.id, 403, "FORBIDDEN"),
            (alice, "missing", 404, "PROJECT_NOT_FOUND"),
        ]:
            response = await http.post(
                "/tasks", headers={"Idempotency-Key": "one"},
                json={"title": "Private", "project_id": project_id},
            )
            assert response.status_code == status, response.text
            assert response.json()["code"] == code
            assert response.headers["x-tenchi-error-source"] == "app"

asyncio.run(main())
""",
    )


def test_server_extensions_preserve_the_database_lifespan(tmp_path: Path) -> None:
    builders = [
        f"def {page}(database_path, routes):\n"
        + indent(_block(page, "return create_app("), "    ")
        for page in ("authentication", "observability", "webhooks")
    ]
    _run_taskboard(
        tmp_path,
        """
import asyncio
from pathlib import Path
from types import SimpleNamespace
from tenchi import create_app, health_route, route, route_group
from tenchi.testing import open_http
from app.features.projects.schemas import MemberAddedWebhook
from app.features.projects.use_cases.receive_member_added_webhook import (
    receive_member_added_webhook,
)
from app.infra.static_token_directory import StaticTokenDirectory
from app.server.context import AppContext
from app.server.runtime import create_context, create_lifespan
from app.shared.users import TokenDirectory
"""
        + _block("webhooks", "member_added_webhook_contract =")
        + _block("webhooks", "def create_member_added_webhook(")
        + _block("authentication", "def create_bearer_hook(")
        + _block("observability", "telemetry =")
        + "\n".join(builders)
        + """
tokens = StaticTokenDirectory({})
authenticate = create_bearer_hook(tokens)
settings = SimpleNamespace(member_webhook_secret=b"local-example")

async def main():
    for build in (authentication, observability, webhooks):
        routes = route_group(health_route())
        if build is webhooks:
            routes = route_group(
                routes,
                route(member_added_webhook_contract, receive_member_added_webhook),
            )
        path = Path(build.__name__ + ".db")
        async with open_http(build(str(path), routes)) as http:
            assert path.is_file()
            assert (await http.get("/health")).status_code == 200

asyncio.run(main())
""",
    )


def test_http_input_adapter_reuses_the_tutorial_behavior(tmp_path: Path) -> None:
    _app(tmp_path)
    schemas = tmp_path / "app/features/todos/schemas.py"
    schemas.write_text(
        schemas.read_text()
        + "\n"
        + _block("build-a-feature", "class CompleteTodoParams(")
    )
    memory = tmp_path / "app/infra/memory_todo_repository.py"
    memory.write_text(
        memory.read_text()
        + "\n"
        + indent(_block("build-a-feature", "self._todos.get(todo_id)"), "    ")
    )
    _write(
        tmp_path,
        "app/features/todos/use_cases/complete_todo.py",
        _block("build-a-feature", "from tenchi.errors import AppError"),
    )
    _write(
        tmp_path,
        "app/features/todos/use_cases/complete_todo_from_request.py",
        _block("execution", "async def complete_todo_from_request("),
    )
    _write(
        tmp_path,
        "app/features/todos/tasks.py",
        _block("execution", 'task("todos.complete",'),
    )
    _run(
        tmp_path,
        """
import asyncio
from tenchi.execution import execute
from tenchi.tools import tool, tool_handler
from app.features.todos.schemas import CompleteTodoParams, Todo
from app.features.todos.tasks import tasks
from app.features.todos.use_cases.complete_todo_from_request import (
    complete_todo_from_request,
)
from app.infra.memory_todo_repository import MemoryTodoRepository
from app.server.context import AppContext

async def main():
    context = AppContext(todos=MemoryTodoRepository())
    todo = await context.todos.create(title="Read the docs")
    declaration = tool("todos.complete", request=CompleteTodoParams, result=Todo,
                       description="Complete a todo.")
    tool_handler(declaration, complete_todo_from_request)
    result = await execute(complete_todo_from_request,
                           request={"todo_id": todo.id}, context=context)
    assert result.id == todo.id
    assert result.completed is True
    assert (await context.todos.get(todo.id)).completed is True

asyncio.run(main())
""",
    )


def test_evaluation_guide_uses_the_documented_port_and_average(tmp_path: Path) -> None:
    _app(tmp_path)
    for path, page, marker in (
        ("features/support/schemas.py", "ai", "class Answer("),
        ("features/support/ports.py", "ai", "class AnswerGenerator("),
        (
            "features/support/evaluations.py",
            "evaluations",
            "async def evaluate_answer(",
        ),
        ("server/evaluations.py", "evaluations", "runner = create_evaluation_runner("),
    ):
        _write(tmp_path, f"app/{path}", _block(page, marker))
    _run(
        tmp_path,
        """
import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import create_autospec
from tenchi.evaluations import evaluation_case, evaluation_group
from app.features.support.evaluations import AnswerCase, answer_quality
from app.features.support.ports import AnswerGenerator
from app.features.support.schemas import Answer
from app.server.evaluations import runner

async def main():
    answers = create_autospec(AnswerGenerator, instance=True, spec_set=True)
    answers.generate.return_value = Answer(text="Within 30 days", tokens=4, cost_usd=0)
    local = replace(runner, context_factory=lambda: SimpleNamespace(answers=answers))
    assert (await local.run()).ok
    answers.generate.assert_awaited_once_with(question=answer_quality.cases[0].input.question)
    for hits in (9, 8):
        cases = tuple(
            evaluation_case(
                f"refunds.case_{i}",
                AnswerCase(
                    question="When?", required_fact="30 days" if i < hits else "never"
                ),
            )
            for i in range(10)
        )
        group = evaluation_group(replace(answer_quality, cases=cases))
        report = await replace(local, evaluations=group).run()
        assert report.evaluations[0].metrics[0].average == hits / 10
        assert report.ok == (hits == 9)

asyncio.run(main())
""",
    )


def test_configuration_guide_rejects_invalid_settings(tmp_path: Path) -> None:
    _run(
        tmp_path,
        _block("configuration", "def load_settings(")
        + _block("configuration", "def test_requires_the_auth_secret(")
        + """
test_requires_the_auth_secret()
env = {
    "APP_ENV": "production",
    "APP_DATABASE_URL": "postgresql://db.example/app",
    "APP_AUTH_SECRET": "  example secret  ",
}
settings = load_settings(env)
assert settings.request_timeout_seconds == 10
assert settings.auth_secret.get_secret_value() == env["APP_AUTH_SECRET"]
for key, values in {
    "APP_AUTH_SECRET": ["", "   "],
    "APP_DATABASE_URL": ["invalid", "https://db.example/app"],
    "APP_REQUEST_TIMEOUT_SECONDS": ["inf", "nan", "0", "-1"],
}.items():
    for value in values:
        with pytest.raises(ValidationError):
            load_settings({**env, key: value})
""",
    )


def test_preflight_guide_checks_an_existing_database_read_only(tmp_path: Path) -> None:
    _app(tmp_path)
    _write(
        tmp_path,
        "app/infra/preflight_database.py",
        _block("preflight", "async def open_preflight_connection("),
    )
    _write(
        tmp_path,
        "app/server/preflight.py",
        _block("preflight", "async def database_connectivity("),
    )
    _run(
        tmp_path,
        """
import asyncio
import sqlite3
from tenchi.preflight import run_preflight
from app.infra.preflight_database import open_preflight_connection
from app.server import preflight

preflight.DATABASE_PATH = "preflight.db"
with sqlite3.connect(preflight.DATABASE_PATH) as connection:
    connection.execute("PRAGMA user_version = 7")

async def main():
    assert (await run_preflight(preflight.checks)).ok
    async with open_preflight_connection(preflight.DATABASE_PATH) as connection:
        try:
            await connection.execute("CREATE TABLE forbidden (id INTEGER)")
        except sqlite3.OperationalError:
            pass
        else:
            raise AssertionError("Preflight connection allowed a write")
    with sqlite3.connect(preflight.DATABASE_PATH) as connection:
        connection.execute("PRAGMA user_version = 6")
    assert not (await run_preflight(preflight.checks)).ok

asyncio.run(main())
""",
    )
