"""Exercise documented changes in generated applications."""

import json
import re
import subprocess
import sys
from pathlib import Path

from tenchi.scaffold import app_files

CONTENT = Path(__file__).parents[1] / "docs" / "content"


def _blocks(page: str) -> list[str]:
    return re.findall(
        r"^```python\n(.*?)^```$",
        (CONTENT / page).read_text(),
        re.MULTILINE | re.DOTALL,
    )


def _write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n")


def _run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def _passes(root: Path, *args: str) -> str:
    result = _run(root, *args)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def _starter(root: Path) -> None:
    for name, content in app_files("my_app").items():
        _write(root, name, content)


def _commit_starter(root: Path) -> str:
    _starter(root)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=root, check=True, capture_output=True, text=True
        ).stdout.strip()

    git("init", "-q")
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "--no-gpg-sign",
        "-qm",
        "Start with Tenchi",
    )
    return git("rev-parse", "HEAD")


def _copy_examples(root: Path, page: str) -> None:
    written: set[str] = set()
    for block in _blocks(page):
        header, _, content = block.partition("\n")
        assert header.startswith(("# app/", "# tests/"))
        name = header.removeprefix("# ")
        assert name not in written, name
        written.add(name)
        _write(root, name, content)


def _quickstart_schema(root: Path) -> None:
    schema = next(
        block
        for block in _blocks("getting-started.mdx")
        if "class CreateTodo(" in block
    )
    _write(root, "app/features/todos/schemas.py", schema)


def test_quickstart_rejects_blank_titles_before_saving(tmp_path: Path) -> None:
    _starter(tmp_path)
    test = next(
        block
        for block in _blocks("getting-started.mdx")
        if "async def test_todo_titles(" in block
    )
    tests = tmp_path / "tests/test_http.py"
    tests.write_text(tests.read_text() + "\n\n" + test)
    args = ("-m", "pytest", "-q", "tests/test_http.py", "-k", "test_todo_titles")
    before = _run(tmp_path, *args)
    assert before.returncode == 1 and "201 == 422" in before.stdout, before.stdout
    _quickstart_schema(tmp_path)
    _passes(tmp_path, *args)
    _passes(tmp_path, "-m", "tenchi.cli", "openapi", "--check", "openapi.json")


def test_agent_walkthrough_catches_a_breaking_change_after_local_checks(
    tmp_path: Path,
) -> None:
    baseline = _commit_starter(tmp_path)
    cli = ("-m", "tenchi.cli")
    app_map = json.loads(_passes(tmp_path, *cli, "map", "--feature", "todos", "--json"))
    assert app_map["summary"]["contracts"] == 2
    test, model = _blocks("agents.mdx")
    tests = tmp_path / "tests/test_http.py"
    tests.write_text(tests.read_text() + "\n\n" + test)
    args = ("-m", "pytest", "-q", "tests/test_http.py", "-k", "test_title_limit")
    before = _run(tmp_path, *args)
    assert before.returncode == 1 and "201 == 422" in before.stdout, before.stdout

    schemas = tmp_path / "app/features/todos/schemas.py"
    original = schemas.read_text()
    schemas.write_text(
        original[: original.index("class CreateTodo")]
        + model
        + original[original.index("\n\nclass Todo") :]
    )
    _passes(tmp_path, *args)
    diff = _run(tmp_path, *cli, "openapi", "--diff", "openapi.json")
    assert diff.returncode == 1 and "maxLength constraint changed" in diff.stdout
    _passes(tmp_path, *cli, "openapi", "--write", "openapi.json")
    result = _run(tmp_path, *cli, "verify", "--base-ref", baseline, "--json")
    assert result.returncode == 1, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["ok"] is False
    assert receipt["check"]["ok"] is True, receipt["check"]
    assert receipt["check"]["counts"]["passed"] == 7
    assert receipt["openapi"]["status"] == "incompatible"
    assert receipt["openapi"]["counts"]["breaking"] == 1


def test_new_feature_keeps_demo_routes_public_and_scopes_bookmarks(
    tmp_path: Path,
) -> None:
    _starter(tmp_path)
    cli = ("-m", "tenchi.cli")
    generate = ("make", "feature", "bookmarks")
    _passes(tmp_path, *cli, *generate, "--dry-run")
    assert not (tmp_path / "app/features/bookmarks").exists()
    _passes(tmp_path, *cli, *generate)
    _copy_examples(tmp_path, "new-feature.mdx")

    todos = tmp_path / "app/features/todos"
    contracts = todos / "contracts.py"
    contracts.write_text(
        contracts.read_text().replace(
            'path="/todos",', 'path="/todos",\n    public=True,'
        )
    )
    unguarded = _run(tmp_path, *cli, "doctor", "--json")
    assert unguarded.returncode == 1
    assert "TENCHI_DOCTOR_AUTHORIZATION_INCONSISTENT" in unguarded.stdout
    for name in ("create_todo.py", "list_todos.py"):
        path = todos / "use_cases" / name
        path.write_text("# doctor: public\n" + path.read_text())

    _passes(
        tmp_path, "-m", "pytest", "-q", "tests/test_bookmarks.py", "tests/test_http.py"
    )
    diff = _run(tmp_path, *cli, "openapi", "--diff", "openapi.json")
    assert diff.returncode == 1
    assert "0 breaking, 2 additive, 0 metadata, 1 unknown" in diff.stdout
    assert "security scheme definitions changed" in diff.stdout
    _passes(tmp_path, *cli, "openapi", "--write", "openapi.json")
    document = json.loads((tmp_path / "openapi.json").read_text())
    assert document["security"] == [{"bearerAuth": []}]
    for method in ("get", "post"):
        assert document["paths"]["/todos"][method]["security"] == []
        operation = document["paths"]["/bookmarks"][method]
        assert "security" not in operation and "401" in operation["responses"]
    checks = json.loads(_passes(tmp_path, *cli, "check", "--json"))
    assert checks["ok"] and checks["counts"]["passed"] == 7


def test_change_plan_reviews_snapshot_before_writing_and_checking(
    tmp_path: Path,
) -> None:
    _starter(tmp_path)
    routes = tmp_path / "app/server/routes.py"
    routes.write_text(
        routes.read_text().replace(
            "route_group(todo_routes)",
            'route_group(todo_routes, health_route(path="/ready"))',
        )
    )
    source = (CONTENT / "change-plans.mdx").read_text()
    commands = re.findall(r"^uv run tenchi (openapi .+|check .+)$", source, re.M)
    assert commands == [
        "openapi --diff openapi.json",
        "openapi --write openapi.json",
        "check --json",
    ]
    snapshot = tmp_path / "openapi.json"
    baseline = snapshot.read_bytes()
    diff, write, check = commands
    cli = ("-m", "tenchi.cli")
    assert "/ready" in _passes(tmp_path, *cli, *diff.split())
    assert snapshot.read_bytes() == baseline
    _passes(tmp_path, *cli, *write.split())
    assert "/ready" in json.loads(snapshot.read_text())["paths"]
    assert json.loads(_passes(tmp_path, *cli, *check.split()))["ok"]


def test_secure_todos_tutorial(tmp_path: Path) -> None:
    _starter(tmp_path)
    _quickstart_schema(tmp_path)

    # Carry forward the feature tutorial's declarations and binding. The
    # security tutorial supplies complete replacements for the implementations.
    feature = _blocks("build-a-feature.mdx")
    params = next(block for block in feature if block.startswith("class CompleteTodo"))
    contract = next(
        block for block in feature if block.startswith("complete_todo_contract =")
    )
    schemas = tmp_path / "app/features/todos/schemas.py"
    schemas.write_text(schemas.read_text() + "\n\n" + params)
    contracts = tmp_path / "app/features/todos/contracts.py"
    contracts.write_text(
        contracts.read_text().replace(
            "from .schemas import CreateTodo, Todo",
            "from app.shared.errors import todo_not_found\n\n"
            "from .schemas import CompleteTodoParams, CreateTodo, Todo",
        )
        + "\n\n"
        + contract
    )
    routes = tmp_path / "app/features/todos/routes.py"
    routes.write_text(
        routes.read_text()
        .replace(
            "from .contracts import CreatedTodoHeaders,",
            "from .contracts import complete_todo_contract, CreatedTodoHeaders,",
        )
        .replace(
            "from .use_cases.create_todo import create_todo",
            "from .use_cases.complete_todo import complete_todo\n"
            "from .use_cases.create_todo import create_todo",
        )
        .replace(
            "    route(list_todos_contract, list_todos),",
            "    route(list_todos_contract, list_todos),\n"
            "    route(complete_todo_contract, complete_todo),",
        )
    )
    _copy_examples(tmp_path, "secure-todos.mdx")

    # The tutorial deliberately changes authentication and tells readers to
    # review that incompatibility before accepting the new snapshot.
    diff = _run(
        tmp_path,
        "-m",
        "tenchi.cli",
        "openapi",
        "--diff",
        "openapi.json",
        "--diff-format",
        "json",
    )
    assert diff.returncode == 1, diff.stdout + diff.stderr
    report = json.loads(diff.stdout)
    assert report["compatible"] is False
    assert report["counts"]["breaking"] > 0
    _passes(tmp_path, "-m", "tenchi.cli", "openapi", "--write", "openapi.json")
    _passes(tmp_path, "-m", "ruff", "check", "--fix", ".")
    _passes(tmp_path, "-m", "ruff", "format", ".")
    _passes(tmp_path, "-m", "pyright", "--pythonpath", sys.executable)
    _passes(tmp_path, "-m", "tenchi.cli", "doctor")
    _passes(tmp_path, "-m", "pytest", "-q")


def test_documented_liveness_bypasses_context_and_preserves_lifespan(
    tmp_path: Path,
) -> None:
    deployment = next(
        block
        for block in _blocks("deployment.mdx")
        if block.startswith("# app/server/deployment.py")
    )
    for name in ("app/__init__.py", "app/server/__init__.py"):
        _write(tmp_path, name, "")
    _write(tmp_path, "app/server/deployment.py", deployment)
    _write(
        tmp_path,
        "app/server/asgi.py",
        """from contextlib import asynccontextmanager
from tenchi.health import health_route
from tenchi.routes import route_group
from tenchi.server import create_app

events = []

@asynccontextmanager
async def lifespan():
    events.append("startup")
    try:
        yield
    finally:
        events.append("shutdown")

async def create_context():
    events.append("database acquisition")
    raise RuntimeError("database unavailable")

app = create_app(
    routes=route_group(health_route(path="/ready")),
    context_factory=create_context,
    lifespan=lifespan,
)
""",
    )
    _passes(
        tmp_path,
        "-c",
        """import asyncio
from tenchi.testing import open_http
from app.server.asgi import events
from app.server.deployment import app

async def main():
    async with open_http(app) as http:
        assert events == ["startup"]
        live = await http.get("/live")
        assert live.status_code == 200
        assert live.json() == {"status": "ok"}
        assert events == ["startup"]
        ready = await http.get("/ready")
        assert ready.status_code == 500
        assert ready.json()["code"] == "INTERNAL_SERVER_ERROR"
        assert (await http.get("/live")).status_code == 200
        assert events == ["startup", "database acquisition"]
    assert events == ["startup", "database acquisition", "shutdown"]

asyncio.run(main())
""",
    )
