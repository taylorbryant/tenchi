import json
from pathlib import Path

import pytest

from tenchi.cli import main
from tenchi.doctor import Finding, run_doctor

EXAMPLE_DIR = Path(__file__).parent.parent / "examples" / "todos"


@pytest.fixture
def app_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    assert main(["new", "my_app"]) == 0
    root = tmp_path / "my_app"
    monkeypatch.chdir(root)
    return root


def messages(findings: list[Finding]) -> list[str]:
    return [finding.render() for finding in findings]


def test_example_app_is_clean() -> None:
    assert run_doctor(EXAMPLE_DIR) == []


def test_fresh_scaffold_is_clean(app_root: Path) -> None:
    assert run_doctor(app_root) == []


def test_generated_incomplete_comments_block_source_and_tests(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text(
        "# tenchi: incomplete\n" + use_case.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    generated_test = app_root / "app/features/todos/tests/test_generated.py"
    generated_test.write_text(
        'NOTICE = "# tenchi: incomplete"\n# tenchi: incomplete\n',
        encoding="utf-8",
    )

    findings = [
        finding
        for finding in run_doctor(app_root)
        if finding.code == "TENCHI_DOCTOR_GENERATED_INCOMPLETE"
    ]

    assert [(finding.path, finding.line) for finding in findings] == [
        ("app/features/todos/tests/test_generated.py", 2),
        ("app/features/todos/use_cases/create_todo.py", 1),
    ]
    assert all(
        "generated placeholder remains" in finding.message for finding in findings
    )


def test_use_case_importing_infra_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text(
        "from app.infra.memory_todo_repository import MemoryTodoRepository\n"
        + use_case.read_text()
    )

    findings = run_doctor(app_root)

    assert len(findings) == 1
    assert findings[0].code == "TENCHI_DOCTOR_FORBIDDEN_IMPORT"
    assert findings[0].path == "app/features/todos/use_cases/create_todo.py"
    assert findings[0].line == 1
    assert "use cases must not import concrete infrastructure" in findings[0].message
    assert "app.infra.memory_todo_repository" in findings[0].message


def test_from_package_import_submodule_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from app.infra import memory_todo_repository  # noqa: F401\n"
        + use_case.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "imports app.infra.memory_todo_repository: use cases must not "
        "import concrete infrastructure" in m
        for m in messages(findings)
    )


def test_relative_import_into_infra_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from ....infra.memory_todo_repository import MemoryTodoRepository\n"
        + use_case.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "app.infra.memory_todo_repository" in m
        and "use cases must not import concrete infrastructure" in m
        for m in messages(findings)
    )


def test_schemas_importing_http_runtime_is_flagged(app_root: Path) -> None:
    schemas = app_root / "app/features/todos/schemas.py"
    schemas.write_text(
        "from starlette.requests import Request  # noqa: F401\n" + schemas.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "starlette.requests" in m and "HTTP runtime" in m for m in messages(findings)
    )


def test_use_case_importing_tenchi_server_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from tenchi.server import create_app  # noqa: F401\n" + use_case.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "tenchi.server" in m and "Tenchi server or client runtime" in m
        for m in messages(findings)
    )


def test_use_case_may_import_app_context_but_not_other_server_modules(
    app_root: Path,
) -> None:
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    original = use_case.read_text()
    assert "from app.server.context import AppContext" in original
    use_case.write_text("import app.server.routes  # noqa: F401\n" + original)

    findings = run_doctor(app_root)

    assert any(
        "app.server.routes" in m and "no other server composition" in m
        for m in messages(findings)
    )
    # The context import present in the original file is never flagged.
    assert not any("imports app.server.context:" in m for m in messages(findings))


def test_feature_routes_importing_infra_is_flagged(app_root: Path) -> None:
    routes = app_root / "app/features/todos/routes.py"
    routes.write_text(
        "import app.infra.port_wiring  # noqa: F401\n" + routes.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "routes must not import concrete infrastructure" in m
        for m in messages(findings)
    )


def test_shared_importing_features_is_flagged(app_root: Path) -> None:
    errors = app_root / "app/shared/errors.py"
    errors.write_text(
        "from app.features.todos.schemas import Todo  # noqa: F401\n"
        + errors.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "shared code must not depend on features" in m for m in messages(findings)
    )


def test_infra_importing_use_cases_is_flagged(app_root: Path) -> None:
    wiring = app_root / "app/infra/port_wiring.py"
    wiring.write_text(
        "from app.features.todos.use_cases.create_todo import create_todo\n"
        + wiring.read_text()
    )

    findings = run_doctor(app_root)

    assert any("infrastructure implements ports" in m for m in messages(findings))


def test_infra_may_import_ports_schemas_and_external_libraries(
    app_root: Path,
) -> None:
    # The scaffold's port_wiring already imports ports and a sibling
    # adapter; add an external library import as well.
    wiring = app_root / "app/infra/port_wiring.py"
    wiring.write_text("import uuid  # noqa: F401\n" + wiring.read_text())

    assert run_doctor(app_root) == []


def test_policy_importing_infra_is_flagged(app_root: Path) -> None:
    policy = app_root / "app/features/todos/policy.py"
    policy.write_text(
        'import app.infra.port_wiring  # noqa: F401\n"""Authorization rules."""\n'
    )

    findings = run_doctor(app_root)

    assert any(
        "policies must not import infrastructure" in m for m in messages(findings)
    )


def test_policy_importing_context_is_flagged(app_root: Path) -> None:
    policy = app_root / "app/features/todos/policy.py"
    policy.write_text("from app.server.context import AppContext  # noqa: F401\n")

    findings = run_doctor(app_root)

    assert any("take their subjects as arguments" in m for m in messages(findings))


def test_use_cases_may_import_policies_across_features(app_root: Path) -> None:
    (app_root / "app/features/todos/policy.py").write_text(
        '"""Rules."""\n\nALLOW = True\n'
    )
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from app.features.todos.policy import ALLOW  # noqa: F401\n"
        + use_case.read_text()
    )

    findings = run_doctor(app_root)

    # No dependency-direction finding for the policy import. (The
    # authorization consistency check may flag the *other* use case; that
    # behavior has its own tests.)
    assert not any("must not import" in m for m in messages(findings))


def test_use_cases_may_import_job_declarations(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text(
        "from app.features.todos.jobs import created_job  # noqa: F401\n"
        + use_case.read_text()
    )

    assert not any("job declarations" in item.message for item in run_doctor(app_root))


def test_job_declarations_must_not_import_consumers(app_root: Path) -> None:
    jobs = app_root / "app/features/todos/jobs.py"
    jobs.write_text(
        "from app.features.todos.use_cases.create_todo import create_todo\n"
    )

    findings = run_doctor(app_root)

    assert any(
        item.path == "app/features/todos/jobs.py"
        and "job declarations must not import use cases" in item.message
        for item in findings
    )


def test_evaluations_may_import_use_cases_but_not_infrastructure(
    app_root: Path,
) -> None:
    evaluations = app_root / "app/features/todos/evaluations.py"
    evaluations.write_text(
        "from app.features.todos.use_cases.create_todo import create_todo\n"
        "from app.infra.port_wiring import open_todo_repository\n"
        "from tenchi.evaluations import evaluation_group\n\n"
        "evaluations = evaluation_group()\n"
    )

    findings = run_doctor(app_root)

    assert len(findings) == 1
    assert findings[0].path == "app/features/todos/evaluations.py"
    assert "evaluations must not import concrete infrastructure" in (
        findings[0].message
    )


def test_unguarded_use_case_in_an_auth_using_app_is_flagged(
    app_root: Path,
) -> None:
    # Make one use case authorization-aware; the other becomes suspicious.
    create = app_root / "app/features/todos/use_cases/create_todo.py"
    create.write_text(
        create.read_text().replace(
            "return await context.todos.create(title=request.title)",
            "assert context.user is not None\n"
            "    return await context.todos.create(title=request.title)",
        )
    )

    findings = run_doctor(app_root)

    assert len(findings) == 1
    assert findings[0].path == "app/features/todos/use_cases/list_todos.py"
    assert findings[0].code == "TENCHI_DOCTOR_AUTHORIZATION_INCONSISTENT"
    assert "no authorization reference" in findings[0].message


def test_public_pragma_silences_the_authorization_check(app_root: Path) -> None:
    create = app_root / "app/features/todos/use_cases/create_todo.py"
    create.write_text(
        create.read_text().replace(
            "return await context.todos.create(title=request.title)",
            "assert context.user is not None\n"
            "    return await context.todos.create(title=request.title)",
        )
    )
    listing = app_root / "app/features/todos/use_cases/list_todos.py"
    listing.write_text("# doctor: public\n" + listing.read_text())

    assert run_doctor(app_root) == []


def test_apps_without_authorization_are_left_alone(app_root: Path) -> None:
    # The fresh scaffold has no authorization anywhere: no findings.
    assert run_doctor(app_root) == []


def test_policy_import_counts_as_authorization(app_root: Path) -> None:
    (app_root / "app/features/todos/policy.py").write_text(
        '"""Rules."""\n\nALLOW = True\n'
    )
    create = app_root / "app/features/todos/use_cases/create_todo.py"
    create.write_text(
        "from app.features.todos.policy import ALLOW  # noqa: F401\n"
        + create.read_text()
    )

    findings = run_doctor(app_root)

    assert len(findings) == 1
    assert findings[0].path == "app/features/todos/use_cases/list_todos.py"


def test_service_identity_helper_counts_as_authorization(app_root: Path) -> None:
    create = app_root / "app/features/todos/use_cases/create_todo.py"
    create.write_text(
        "from app.shared.users import require_service\n\n\n"
        "async def create_todo(context: object) -> None:\n"
        "    require_service(None, 'provider')\n"
    )
    listing = app_root / "app/features/todos/use_cases/list_todos.py"
    listing.write_text("# doctor: public\n" + listing.read_text())

    assert run_doctor(app_root) == []


def test_context_service_dependency_does_not_imply_authorization(
    app_root: Path,
) -> None:
    create = app_root / "app/features/todos/use_cases/create_todo.py"
    create.write_text(
        "async def create_todo(context: object) -> None:\n    print(context.service)\n"
    )

    assert run_doctor(app_root) == []


def test_missing_prescribed_modules_are_flagged(app_root: Path) -> None:
    (app_root / "app/server/asgi.py").unlink()

    findings = run_doctor(app_root)

    assert messages(findings) == [
        "app/server/asgi.py  missing (expected by the prescribed structure)"
    ]
    assert findings[0].code == "TENCHI_DOCTOR_MISSING_STRUCTURE"


@pytest.mark.parametrize(
    "relative",
    [
        "app/server/evaluations.py",
        "app/server/jobs.py",
        "app/server/preflight.py",
        "app/server/tasks.py",
        "app/server/tools.py",
    ],
)
def test_optional_composition_modules_are_not_required(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    relative: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["new", "my_app", "--full"]) == 0
    root = tmp_path / "my_app"
    monkeypatch.chdir(root)
    (root / relative).unlink()

    assert run_doctor(root) == []


def test_feature_package_initializer_cannot_import_infrastructure(
    app_root: Path,
) -> None:
    initializer = app_root / "app/features/todos/__init__.py"
    initializer.write_text("import app.infra.port_wiring\n", encoding="utf-8")

    findings = run_doctor(app_root)

    assert any(
        finding.path == "app/features/todos/__init__.py"
        and finding.code == "TENCHI_DOCTOR_FORBIDDEN_IMPORT"
        and "feature packages must not import infrastructure" in finding.message
        for finding in findings
    )


@pytest.mark.parametrize(
    ("path", "statement"),
    [
        ("app/__init__.py", "from .infra import port_wiring"),
        ("app/__init__.py", "from app.server import asgi"),
        ("app/__init__.py", "from app import features"),
        ("app/features/__init__.py", "from tenchi import ToolInputError"),
        ("app/features/__init__.py", "from ..server import context"),
        ("app/features/__init__.py", "from . import todos"),
        ("app/shared/__init__.py", "import app.features.todos"),
    ],
)
def test_initializers_cannot_introduce_layer_dependencies(
    app_root: Path, path: str, statement: str
) -> None:
    (app_root / path).write_text(statement + "\n", encoding="utf-8")
    assert any(
        finding.path == path
        and finding.line == 1
        and finding.code == "TENCHI_DOCTOR_FORBIDDEN_IMPORT"
        for finding in run_doctor(app_root)
    )


def test_unknown_packages_are_reported_even_without_initializers(
    app_root: Path,
) -> None:
    files = ["app/lib/__init__.py", "app/lib/deep/util.py", "app/other/helpers.py"]
    for relative in files:
        path = app_root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import app.server.asgi\n", encoding="utf-8")

    assert [
        finding.path
        for finding in run_doctor(app_root)
        if finding.code == "TENCHI_DOCTOR_UNRECOGNIZED_APP_MODULE"
    ] == files


def test_top_level_application_modules_are_rejected(app_root: Path) -> None:
    (app_root / "app/helpers.py").write_text(
        "import app.infra.port_wiring\n",
        encoding="utf-8",
    )

    findings = run_doctor(app_root)

    assert any(
        finding.path == "app/helpers.py"
        and finding.code == "TENCHI_DOCTOR_UNRECOGNIZED_APP_MODULE"
        for finding in findings
    )


def test_symlinked_application_directories_are_rejected(app_root: Path) -> None:
    source = app_root / "linked-feature"
    source.mkdir()
    (source / "schemas.py").write_text("VALUE = 1\n", encoding="utf-8")
    linked = app_root / "app/features/linked"
    linked.symlink_to(source, target_is_directory=True)

    findings = run_doctor(app_root)

    assert any(
        finding.path == "app/features/linked"
        and finding.code == "TENCHI_DOCTOR_SYMLINKED_PATH"
        for finding in findings
    )


def test_symlinked_application_files_are_rejected_without_reading_them(
    app_root: Path,
) -> None:
    outside = app_root / "outside.py"
    outside.write_text("import app.infra.port_wiring\n", encoding="utf-8")
    linked = app_root / "app/features/todos/linked.py"
    linked.symlink_to(outside)

    findings = run_doctor(app_root)

    assert any(
        finding.path == "app/features/todos/linked.py"
        and finding.code == "TENCHI_DOCTOR_SYMLINKED_PATH"
        for finding in findings
    )
    assert not any(
        finding.path == "app/features/todos/linked.py"
        and finding.code == "TENCHI_DOCTOR_FORBIDDEN_IMPORT"
        for finding in findings
    )


def test_feature_tests_are_exempt(app_root: Path) -> None:
    feature_test = app_root / "app/features/todos/tests/test_create_todo.py"
    assert "from app.infra" in feature_test.read_text()

    assert run_doctor(app_root) == []


def test_unparseable_module_is_reported_not_crashed(app_root: Path) -> None:
    (app_root / "app/features/todos/schemas.py").write_text("def broken(:\n")

    findings = run_doctor(app_root)

    assert any("could not parse" in m for m in messages(findings))
    assert findings[0].code == "TENCHI_DOCTOR_SYNTAX_ERROR"


def test_non_utf8_module_is_reported_not_crashed(app_root: Path) -> None:
    path = app_root / "app/features/todos/schemas.py"
    path.write_bytes(b"title = 'caf\xe9'\n")

    findings = run_doctor(app_root)

    assert messages(findings) == [
        "app/features/todos/schemas.py  could not read UTF-8 source: UnicodeDecodeError"
    ]
    assert findings[0].code == "TENCHI_DOCTOR_SOURCE_ERROR"


def test_doctor_cli_reports_and_exits_nonzero(
    app_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["doctor"]) == 0
    assert "no problems found" in capsys.readouterr().out

    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text("import app.infra.port_wiring\n" + use_case.read_text())

    assert main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "app/features/todos/use_cases/create_todo.py:1" in out
    assert "1 problem(s) found" in out


def test_doctor_json_has_versioned_stable_diagnostics(
    app_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["doctor", "--json"]) == 0
    clean = json.loads(capsys.readouterr().out)
    assert clean["schema_version"] == 13
    assert clean["ok"] is True
    assert clean["diagnostics"] == []

    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text("import app.infra.port_wiring\n" + use_case.read_text())

    assert main(["doctor", "--json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False
    assert report["diagnostics"] == [
        {
            "code": "TENCHI_DOCTOR_FORBIDDEN_IMPORT",
            "severity": "error",
            "message": report["diagnostics"][0]["message"],
            "path": "app/features/todos/use_cases/create_todo.py",
            "line": 1,
        }
    ]


def test_doctor_cli_requires_app_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["doctor"]) == 1
    assert "run this from an application root" in capsys.readouterr().err


def test_syntax_error_in_server_module_is_a_finding(app_root: Path) -> None:
    (app_root / "app/server/asgi.py").write_text("def broken(:\n")

    findings = run_doctor(app_root)

    assert any("could not parse" in m for m in messages(findings))


def test_from_app_server_import_context_is_allowed_in_use_cases(
    app_root: Path,
) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    source = use_case.read_text()
    source = source.replace(
        "from app.server.context import AppContext",
        "from app.server import context",
    ).replace("AppContext", "context.AppContext")
    use_case.write_text(source)

    assert run_doctor(app_root) == []


def test_pragma_inside_a_docstring_does_not_exempt(app_root: Path) -> None:
    guarded = app_root / "app/features/todos/use_cases/create_todo.py"
    guarded.write_text(
        "from app.server.context import AppContext\n\n\n"
        "async def create_todo(context: AppContext) -> None:\n"
        "    if context.user is None:\n"
        "        raise ValueError\n"
    )
    unguarded = app_root / "app/features/todos/use_cases/delete_todo.py"
    unguarded.write_text(
        '"""Not really `# doctor: public` — just mentions it."""\n\n\n'
        "async def delete_todo(context: object) -> None:\n"
        "    return None\n"
    )

    findings = run_doctor(app_root)

    assert any("no authorization reference" in m for m in messages(findings))


def test_domain_user_attribute_is_not_an_authorization_guard(
    app_root: Path,
) -> None:
    guarded = app_root / "app/features/todos/use_cases/create_todo.py"
    guarded.write_text(
        "from app.server.context import AppContext\n\n\n"
        "async def create_todo(context: AppContext) -> None:\n"
        "    if context.user is None:\n"
        "        raise ValueError\n"
    )
    # Reads .user off a domain object, never off the context: unguarded.
    sneaky = app_root / "app/features/todos/use_cases/delete_todo.py"
    sneaky.write_text(
        "async def delete_todo(request: object, context: object) -> None:\n"
        "    print(request.user)\n"
    )

    findings = run_doctor(app_root)

    assert any(
        "delete_todo" in m and "no authorization reference" in m
        for m in messages(findings)
    )


def test_shared_importing_policy_is_flagged(app_root: Path) -> None:
    (app_root / "app/features/todos/policy.py").write_text(
        "def can_edit() -> bool:\n    return True\n"
    )
    (app_root / "app/shared/helpers.py").write_text(
        "from app.features.todos.policy import can_edit\n"
    )

    findings = run_doctor(app_root)

    assert any("must not depend on features" in m for m in messages(findings))


def test_unrecognized_feature_module_is_flagged(app_root: Path) -> None:
    (app_root / "app/features/todos/helpers.py").write_text(
        "from app.infra.memory_todo_repository import MemoryTodoRepository\n"
    )

    findings = run_doctor(app_root)

    assert any("unrecognized feature module" in m for m in messages(findings))
    assert findings[0].code == "TENCHI_DOCTOR_UNRECOGNIZED_FEATURE_MODULE"


def test_feature_tasks_may_bind_use_cases_but_not_infrastructure(
    app_root: Path,
) -> None:
    tasks = app_root / "app/features/todos/tasks.py"
    tasks.write_text(
        "from app.features.todos.use_cases.create_todo import create_todo\n"
        "from tenchi.tasks import task\n"
        "create_task = task('todos.create', create_todo)\n"
    )

    assert not any(
        finding.path == tasks.relative_to(app_root).as_posix()
        for finding in run_doctor(app_root)
    )

    tasks.write_text(
        tasks.read_text()
        + "from app.infra.memory_todo_repository import MemoryTodoRepository\n"
    )
    assert any(
        finding.path == tasks.relative_to(app_root).as_posix()
        and "must not import concrete infrastructure" in finding.message
        for finding in run_doctor(app_root)
    )


def test_feature_tools_may_bind_use_cases_but_not_infrastructure(
    app_root: Path,
) -> None:
    tools = app_root / "app/features/todos/tools.py"
    tools.write_text(
        "from app.features.todos.schemas import Todo\n"
        "from app.features.todos.use_cases.list_todos import list_todos\n"
        "from tenchi.tools import tool, tool_handler\n"
        "declaration = tool(\n"
        "    'todos.list', result=list[Todo], description='List todos.',\n"
        "    read_only=True,\n"
        ")\n"
        "binding = tool_handler(declaration, list_todos)\n"
    )

    assert not any(
        finding.path == tools.relative_to(app_root).as_posix()
        for finding in run_doctor(app_root)
    )

    tools.write_text(
        tools.read_text()
        + "from app.infra.memory_todo_repository import MemoryTodoRepository\n"
    )
    assert any(
        finding.path == tools.relative_to(app_root).as_posix()
        and "tools must not import concrete infrastructure" in finding.message
        for finding in run_doctor(app_root)
    )


def test_use_cases_must_not_import_tool_declarations(app_root: Path) -> None:
    tools = app_root / "app/features/todos/tools.py"
    tools.write_text("search_tool = object()\n")
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from app.features.todos.tools import search_tool  # noqa: F401\n"
        + use_case.read_text()
    )

    assert any(
        finding.path == use_case.relative_to(app_root).as_posix()
        and "use cases must not import tool declarations" in finding.message
        for finding in run_doctor(app_root)
    )


@pytest.mark.parametrize(
    "statement",
    [
        "from tenchi.tasks import task",
        "from tenchi import create_task_runner",
    ],
)
def test_use_cases_must_not_import_task_declarations(
    app_root: Path,
    statement: str,
) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text(f"{statement}\n" + use_case.read_text())

    findings = run_doctor(app_root)

    assert any(
        finding.path == use_case.relative_to(app_root).as_posix()
        and "use cases must not import task declarations" in finding.message
        for finding in findings
    )


@pytest.mark.parametrize(
    ("relative", "message"),
    [
        (
            "app/features/todos/schemas.py",
            "domain and schema code must not import task declarations",
        ),
        (
            "app/features/todos/ports.py",
            "ports must not import task declarations",
        ),
    ],
)
def test_lower_feature_layers_must_not_import_task_declarations(
    app_root: Path,
    relative: str,
    message: str,
) -> None:
    module = app_root / relative
    module.write_text("from tenchi.tasks import task\n" + module.read_text())

    findings = run_doctor(app_root)

    assert any(
        finding.path == relative and message in finding.message for finding in findings
    )


def test_use_case_importing_tenchi_execution_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/create_todo.py"
    use_case.write_text("from tenchi.execution import execute\n" + use_case.read_text())

    findings = run_doctor(app_root)

    assert any(
        "must not import the Tenchi server or client runtime" in m
        for m in messages(findings)
    )


def test_root_reexport_of_runtime_names_is_flagged(app_root: Path) -> None:
    use_case = app_root / "app/features/todos/use_cases/list_todos.py"
    use_case.write_text(
        "from tenchi import execute  # noqa: F401\n" + use_case.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        "tenchi.execute" in m and "Tenchi server or client runtime" in m
        for m in messages(findings)
    )


def test_root_reexport_of_declaration_names_is_allowed(app_root: Path) -> None:
    contracts = app_root / "app/features/todos/contracts.py"
    contracts.write_text(
        "from tenchi import contract  # noqa: F401\n" + contracts.read_text()
    )

    assert run_doctor(app_root) == []


@pytest.mark.parametrize(
    "name",
    ["EvaluationBudgetStatus", "MAX_EVALUATION_TOKENS"],
)
def test_root_reexport_of_evaluation_names_is_flagged(
    app_root: Path,
    name: str,
) -> None:
    schemas = app_root / "app/features/todos/schemas.py"
    schemas.write_text(
        f"from tenchi import {name}  # noqa: F401\n" + schemas.read_text()
    )

    findings = run_doctor(app_root)

    assert any(
        f"tenchi.{name}" in message and "must not import evaluations" in message
        for message in messages(findings)
    )
