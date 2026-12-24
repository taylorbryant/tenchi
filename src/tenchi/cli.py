"""The ``tenchi`` command-line interface.

Commands are intentionally few and reliable:

- ``tenchi new <name>`` scaffolds a new application with the prescribed
  structure. Select jobs or tools with repeatable ``--with`` or use ``--full``.
- ``tenchi make feature <name>`` generates a feature skeleton; ``tenchi
  make use-case <feature> <name>`` generates a use-case stub and test.
  Repeat ``--with`` to select optional feature modules. ``tenchi make
  capability <jobs|tools>`` adds composition and snapshot files.
  Generators create files and print wiring instructions — they never edit
  existing modules, because dependency wiring stays explicit and app-owned.
- ``tenchi routes`` prints the application's bound route table.
- ``tenchi jobs`` and ``tenchi tools`` print, write, check, or compatibility-diff
  application's durable job-message and tool manifests.
- ``tenchi map`` builds a source-backed graph of the application.
- ``tenchi openapi`` prints, writes, checks, or compatibility-diffs the
  application's canonical OpenAPI document.
- ``tenchi doctor`` checks dependency direction and prescribed structure.
- ``tenchi check`` runs the complete application validation loop.
- ``tenchi verify`` protects repository policy and adds architecture plus
  Git-baseline compatibility evidence.
- ``tenchi preflight`` observes the target deployment environment.
- ``tenchi eval`` snapshots, discovers, and runs application-owned AI evaluations.
- ``tenchi task`` discovers and runs validated operational tasks.
- ``tenchi mcp`` serves the same structured operations to MCP-aware agents.
- ``tenchi dev`` serves the application with uvicorn and reload.

The ``routes``, ``jobs``, ``tools``, ``map``, ``openapi``, ``check``, ``verify``,
``preflight``, ``eval``, ``task``, ``mcp``, and ``dev`` commands rely on the
structural convention that ``app/server/routes.py`` exposes ``routes`` and
``api_routes``,
``app/server/tools.py`` exposes ``tools``,
``app/server/preflight.py`` exposes ``checks``, ``app/server/tasks.py`` exposes
``runner``, ``app/server/evaluations.py`` exposes ``runner``,
``app/server/jobs.py`` exposes ``jobs``, and
``app/server/asgi.py`` exposes ``app``; targets can be overridden by flag.
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import sys
from collections.abc import Sequence
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import cast

from ._app_map import MapSelectionError, format_app_map, map_app, project_app_map
from ._app_map_models import AppMapNodeKind
from ._capability_operations import make_capability_result
from ._checks import run_check
from ._cli_evaluations import evaluation_snapshot, list_evaluations, run_evaluations
from ._cli_manifests import run_jobs_command, run_tools_command
from ._cli_openapi import run_openapi_command
from ._cli_operations import (
    ContractLoadError,
    doctor_result,
    make_feature_result,
    make_use_case_result,
    openapi_defaults,
    routes_result,
    valid_name,
    write_files,
)
from ._cli_output import (
    fail,
    print_agent_json,
    print_operation_error,
    render_operation_error,
)
from ._cli_parser import build_parser
from ._cli_results import (
    AgentOperationName,
    CheckResult,
    MakeResult,
)
from ._composition import load_optional_groups
from ._openapi_operations import (
    OperationError,
    isolated_project_imports,
    load_route_group,
    project_path,
    resolve_git_commit,
)
from ._preflight_operations import (
    discard_preflight_output,
    load_preflight_group,
    preflight_result,
)
from ._task_operations import load_task_runner, task_list_result, task_run_result
from ._verify_operations import VerificationResult, verification_result
from .errors import ConfigurationError
from .routes import RouteGroup
from .scaffold import app_files

_AGENT_COMMAND_OPERATIONS: dict[str, AgentOperationName] = {
    "make": "make",
    "routes": "routes",
    "jobs": "jobs",
    "tools": "tools",
    "map": "map",
    "openapi": "openapi",
    "doctor": "doctor",
    "check": "check",
    "verify": "verify",
    "preflight": "preflight",
}


def _structured_json_requested(argv: Sequence[str]) -> bool:
    """Return whether *argv* asks the CLI to reserve stdout for JSON."""
    if "--json" in argv or "--diff-format=json" in argv:
        return True
    return any(
        argument == "--diff-format"
        and index + 1 < len(argv)
        and argv[index + 1] == "json"
        for index, argument in enumerate(argv)
    )


def _agent_operation_from_argv(argv: Sequence[str]) -> AgentOperationName:
    """Identify the stable operation name without parsing untrusted arguments."""
    if not argv:
        return "cli"
    command = argv[0]
    if command == "eval":
        if len(argv) > 1 and argv[1] in {"list", "snapshot", "run"}:
            return cast(AgentOperationName, f"eval.{argv[1]}")
        return "cli"
    if command == "task":
        if len(argv) > 1 and argv[1] in {"list", "run"}:
            return cast(AgentOperationName, f"task.{argv[1]}")
        return "cli"
    return _AGENT_COMMAND_OPERATIONS.get(command, "cli")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = tuple(sys.argv[1:] if argv is None else argv)
    structured_json = _structured_json_requested(raw_argv)
    if structured_json and any(argument in {"-h", "--help"} for argument in raw_argv):
        print_operation_error(
            operation=_agent_operation_from_argv(raw_argv),
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="Structured JSON output cannot be combined with help.",
            details=None,
        )
        return 2
    if structured_json:
        try:
            with (
                open(os.devnull, "w", encoding="utf-8") as parser_stderr,
                redirect_stderr(parser_stderr),
            ):
                args = parser.parse_args(raw_argv)
        except SystemExit as exc:
            if exc.code == 0:
                raise
            print_operation_error(
                operation=_agent_operation_from_argv(raw_argv),
                code="TENCHI_CLI_INVALID_ARGUMENTS",
                message="Command arguments are invalid.",
                details=None,
            )
            return 2
    else:
        args = parser.parse_args(raw_argv)

    if args.command == "new":
        return _new(args.name, full=args.full, capabilities=args.capabilities)
    if args.command == "make":
        if args.artifact == "feature":
            return _make_feature(
                args.name,
                capabilities=args.capabilities,
                dry_run=args.dry_run,
                as_json=args.json,
            )
        if args.artifact == "capability":
            return _render_make_result(
                make_capability_result(
                    Path.cwd(), name=args.name, dry_run=args.dry_run
                ),
                as_json=args.json,
            )
        return _make_use_case(
            args.feature,
            args.name,
            from_contract=args.from_contract,
            change_plan_path=args.plan,
            change_plan_base_ref=args.base_ref,
            dry_run=args.dry_run,
            as_json=args.json,
        )
    if args.command == "routes":
        return _routes(args.target, as_json=args.json)
    if args.command == "tools":
        return run_tools_command(
            args.target,
            as_json=args.json,
            write=args.write,
            check=args.check,
            diff=args.diff,
            diff_ref=args.diff_ref,
            snapshot=args.snapshot,
            diff_format=args.diff_format,
            allow_missing_baseline=args.allow_missing_baseline,
        )
    if args.command == "jobs":
        return run_jobs_command(
            args.target,
            as_json=args.json,
            write=args.write,
            check=args.check,
            diff=args.diff,
            diff_ref=args.diff_ref,
            snapshot=args.snapshot,
            diff_format=args.diff_format,
            allow_missing_baseline=args.allow_missing_baseline,
        )
    if args.command == "map":
        return _map_app(
            args.target,
            evaluations_target=args.evaluations,
            tasks_target=args.tasks,
            jobs_target=args.jobs,
            tools_target=args.tools,
            feature=args.feature,
            kinds=args.kinds,
            impact=args.impact,
            as_json=args.json,
        )
    if args.command == "openapi":
        return run_openapi_command(
            args.target,
            args.title,
            args.version,
            description=args.description,
            security_json=args.security,
            write=args.write,
            check=args.check,
            diff=args.diff,
            diff_ref=args.diff_ref,
            snapshot=args.snapshot,
            diff_format=args.diff_format,
        )
    if args.command == "doctor":
        return _doctor(as_json=args.json)
    if args.command == "check":
        return _check(
            routes=args.routes,
            title=args.title,
            version=args.version,
            description=args.description,
            snapshot=args.snapshot,
            evaluations=args.evaluations,
            evaluation_snapshot=args.evaluation_snapshot,
            jobs=args.jobs,
            job_snapshot=args.job_snapshot,
            tools=args.tools,
            tool_snapshot=args.tool_snapshot,
            security_json=args.security,
            timeout_seconds=args.timeout,
            as_json=args.json,
        )
    if args.command == "verify":
        return _verify(
            base_ref=args.base_ref,
            routes=args.routes,
            evaluations=args.evaluations,
            tasks=args.tasks,
            jobs=args.jobs,
            tools=args.tools,
            title=args.title,
            version=args.version,
            description=args.description,
            snapshot=args.snapshot,
            job_snapshot=args.job_snapshot,
            evaluation_snapshot=args.evaluation_snapshot,
            tool_snapshot=args.tool_snapshot,
            allow_missing_job_baseline=args.allow_missing_job_baseline,
            allow_missing_tool_baseline=args.allow_missing_tool_baseline,
            allow_missing_evaluation_baseline=(args.allow_missing_evaluation_baseline),
            change_plan=args.change_plan,
            security_json=args.security,
            timeout_seconds=args.timeout,
            as_json=args.json,
        )
    if args.command == "preflight":
        return _preflight(
            args.target,
            timeout=args.timeout,
            as_json=args.json,
        )
    if args.command == "eval":
        if args.eval_command == "list":
            return list_evaluations(args.target, as_json=args.json)
        if args.eval_command == "snapshot":
            return evaluation_snapshot(
                args.target,
                write=args.write,
                check=args.check,
                diff=args.diff,
                diff_ref=args.diff_ref,
                snapshot=args.snapshot,
                diff_format=args.diff_format,
                allow_missing_baseline=args.allow_missing_baseline,
            )
        return run_evaluations(
            args.target,
            args.name,
            concurrency=args.concurrency,
            timeout=args.timeout,
            as_json=args.json,
        )
    if args.command == "task":
        if args.task_command == "list":
            return _task_list(args.target, as_json=args.json)
        return _task_run(
            args.target,
            args.name,
            input_json=args.input,
            as_json=args.json,
        )
    if args.command == "mcp":
        return _mcp(
            root=args.root,
            routes=args.routes,
            api_routes=args.api_routes,
            snapshot=args.snapshot,
            title=args.title,
            version=args.version,
            description=args.description,
            security_json=args.security,
            preflight=args.preflight,
            evaluations=args.evaluations,
            tasks=args.tasks,
            jobs=args.jobs,
            tools=args.tools,
            allow_task_runs=args.allow_task_runs,
            allow_evaluation_runs=args.allow_evaluation_runs,
            job_snapshot=args.job_snapshot,
            tool_snapshot=args.tool_snapshot,
            evaluation_snapshot=args.evaluation_snapshot,
        )
    return _dev(args.app, args.host, args.port, reload=not args.no_reload)


def _new(name: str, *, full: bool, capabilities: Sequence[str]) -> int:
    if not valid_name(name):
        fail(
            f"tenchi new: {name!r} is not a valid application name; "
            "use snake_case, such as 'my_app'"
        )
        return 1

    target = Path(name)
    if target.exists():
        fail(f"tenchi new: {name}/ already exists")
        return 1

    write_files(target, app_files(name, full=full, capabilities=capabilities))

    print(f"Created {name}/")
    print()
    print("Next steps:")
    print(f"  cd {name}")
    print("  uv sync")
    print("  uv run tenchi check")
    print("  uv run tenchi dev")
    print("  Swagger UI: http://127.0.0.1:8000/docs")
    return 0


def _make_feature(
    name: str, *, capabilities: Sequence[str], dry_run: bool, as_json: bool
) -> int:
    result = make_feature_result(
        Path.cwd(), name=name, dry_run=dry_run, capabilities=capabilities
    )
    return _render_make_result(result, as_json=as_json)


def _make_use_case(
    feature: str,
    name: str,
    *,
    from_contract: str | None,
    change_plan_path: str | None,
    change_plan_base_ref: str | None,
    dry_run: bool,
    as_json: bool,
) -> int:
    root = Path.cwd()
    change_plan_commit: str | None = None
    resolved_change_plan_base_ref: str | None = None
    normalized_change_plan_path: str | None = None
    if change_plan_path is None and change_plan_base_ref is not None:
        return render_operation_error(
            operation="make",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="A generation baseline requires a change plan.",
            details=None,
            as_json=as_json,
            human_message="tenchi make use-case: --base-ref requires --plan",
        )
    if change_plan_path is not None:
        if from_contract is None:
            return render_operation_error(
                operation="make",
                code="TENCHI_CLI_INVALID_ARGUMENTS",
                message="Change plans require contract-driven generation.",
                details=None,
                as_json=as_json,
                human_message="tenchi make use-case: --plan requires --from-contract",
            )
        try:
            resolved_change_plan_base_ref = change_plan_base_ref or "HEAD"
            normalized_change_plan_path = (
                project_path(
                    root,
                    change_plan_path,
                    label="change plan",
                )
                .relative_to(root.resolve())
                .as_posix()
            )
            change_plan_commit = resolve_git_commit(root, resolved_change_plan_base_ref)
        except OperationError as exc:
            return render_operation_error(
                operation="make",
                code="TENCHI_CLI_OPERATION_FAILED",
                message="Could not prepare the requested change plan.",
                details={
                    "path": change_plan_path,
                    "base_ref": resolved_change_plan_base_ref or "HEAD",
                },
                as_json=as_json,
                human_message=f"tenchi make use-case: {exc}",
            )
    try:
        if from_contract is None:
            result = make_use_case_result(
                root,
                feature=feature,
                name=name,
                dry_run=dry_run,
            )
        else:
            contract_module = f"app.features.{feature}.contracts"
            with (
                isolated_project_imports(root, module_names=(contract_module,)),
                redirect_stdout(sys.stderr if as_json else sys.stdout),
            ):
                result = make_use_case_result(
                    root,
                    feature=feature,
                    name=name,
                    dry_run=dry_run,
                    from_contract=from_contract,
                    change_plan_path=normalized_change_plan_path,
                    change_plan_baseline_ref=(
                        resolved_change_plan_base_ref
                        if change_plan_commit is not None
                        else None
                    ),
                    change_plan_baseline_commit=change_plan_commit,
                )
    except ContractLoadError as exc:
        return render_operation_error(
            operation="make",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load the requested contract.",
            details={"target": from_contract or ""},
            as_json=as_json,
            human_message=f"tenchi make use-case: {exc}",
        )
    except ConfigurationError as exc:
        return render_operation_error(
            operation="make",
            code="TENCHI_CLI_CONFIGURATION_INVALID",
            message="The requested contract cannot drive use-case generation.",
            details={"target": from_contract or ""},
            as_json=as_json,
            human_message=f"tenchi make use-case: {exc}",
        )
    return _render_make_result(result, as_json=as_json)


def _render_make_result(result: MakeResult, *, as_json: bool) -> int:
    if as_json:
        print_agent_json("make", result.as_dict())
        return 0 if result.ok else 1
    if not result.ok:
        fail(result.error or "tenchi make: generation failed")
        return 1

    if result.dry_run:
        for path in result.files:
            print(f"Would create {path}")
    elif result.artifact == "feature":
        print(f"Created app/features/{result.name}/")
    else:
        for path in result.files:
            print(f"Created {path}")
    if result.change_plan_path is not None:
        action = "Would write" if result.dry_run else "Wrote"
        print(f"{action} change plan {result.change_plan_path}")
    if result.change_plan is not None:
        print(f"Change plan: {result.change_plan.plan_id}")
    print()
    print("Next steps:")
    for index, step in enumerate(result.next_steps, start=1):
        print(f"  {index}. {step}")
    return 0


def _doctor(*, as_json: bool) -> int:
    root = Path.cwd()
    result = doctor_result(root)
    if as_json:
        print_agent_json("doctor", result.as_dict())
        return 0 if result.ok else 1
    if (
        result.diagnostics
        and result.diagnostics[0].code == "TENCHI_DOCTOR_APP_ROOT_NOT_FOUND"
    ):
        fail(f"tenchi doctor: {result.diagnostics[0].message}")
        return 1

    if result.ok:
        print("doctor: no problems found")
        return 0

    for diagnostic in result.diagnostics:
        location = (
            f"{diagnostic.path}:{diagnostic.line}"
            if diagnostic.line is not None
            else diagnostic.path
        )
        print(f"{location}  {diagnostic.message}")
    print()
    print(f"doctor: {len(result.diagnostics)} problem(s) found")
    return 1


def _check(
    *,
    routes: str,
    evaluations: str,
    jobs: str,
    tools: str,
    title: str | None,
    version: str | None,
    description: str | None,
    snapshot: str,
    evaluation_snapshot: str,
    job_snapshot: str,
    tool_snapshot: str,
    security_json: str | None,
    timeout_seconds: float,
    as_json: bool,
) -> int:
    root = Path.cwd()
    title, version, description, security_json = openapi_defaults(
        root,
        routes=routes,
        title=title,
        version=version,
        description=description,
        security_json=security_json,
    )
    result = run_check(
        root,
        routes=routes,
        title=title,
        version=version,
        description=description,
        snapshot=snapshot,
        evaluations=evaluations,
        evaluation_snapshot=evaluation_snapshot,
        jobs=jobs,
        job_snapshot=job_snapshot,
        tools=tools,
        tool_snapshot=tool_snapshot,
        security_json=security_json,
        timeout_seconds=timeout_seconds,
    )
    if as_json:
        print_agent_json("check", result.as_dict())
    else:
        _render_check_result(result)
    return 0 if result.ok else 1


def _render_check_result(result: CheckResult) -> None:
    if result.error is not None:
        fail(f"tenchi check: {result.error}")
        return

    for step in result.steps:
        print(f"[{step.status}] {step.name} ({step.duration_seconds:.2f}s)")
        if step.status == "passed":
            continue
        print(f"  command: {shlex.join(step.command)}")
        if step.stdout:
            marker = " (tail retained)" if step.stdout_truncated else ""
            print(f"  stdout{marker}:")
            print(step.stdout.rstrip())
        if step.stderr:
            marker = " (tail retained)" if step.stderr_truncated else ""
            print(f"  stderr{marker}:")
            print(step.stderr.rstrip())

    passed = sum(step.status == "passed" for step in result.steps)
    total = len(result.steps)
    summary = "passed" if result.ok else "failed"
    print()
    print(
        f"check: {summary} ({passed}/{total} steps passed in "
        f"{result.duration_seconds:.2f}s)"
    )


def _verify(
    *,
    base_ref: str,
    routes: str,
    evaluations: str,
    tasks: str,
    jobs: str,
    tools: str,
    title: str | None,
    version: str | None,
    description: str | None,
    snapshot: str,
    job_snapshot: str,
    evaluation_snapshot: str,
    tool_snapshot: str,
    allow_missing_job_baseline: bool,
    allow_missing_tool_baseline: bool,
    allow_missing_evaluation_baseline: bool,
    change_plan: str | None,
    security_json: str | None,
    timeout_seconds: float,
    as_json: bool,
) -> int:
    with redirect_stdout(sys.stderr if as_json else sys.stdout):
        result = verification_result(
            Path.cwd(),
            base_ref=base_ref,
            routes=routes,
            evaluations=evaluations,
            tasks=tasks,
            jobs=jobs,
            tools=tools,
            title=title,
            version=version,
            description=description,
            snapshot=snapshot,
            job_snapshot=job_snapshot,
            evaluation_snapshot=evaluation_snapshot,
            tool_snapshot=tool_snapshot,
            allow_missing_job_baseline=allow_missing_job_baseline,
            allow_missing_tool_baseline=allow_missing_tool_baseline,
            allow_missing_evaluation_baseline=allow_missing_evaluation_baseline,
            change_plan=change_plan,
            security_json=security_json,
            timeout_seconds=timeout_seconds,
        )
    if as_json:
        print_agent_json("verify", result.as_dict())
    else:
        _render_verification_result(result)
    return 0 if result.ok else 1


def _render_verification_result(result: VerificationResult) -> None:
    commit = result.baseline_commit or "unresolved"
    print(f"Baseline: {result.baseline_ref} -> {commit}")
    if result.source is not None:
        state = "dirty" if result.source.dirty else "clean"
        print(
            f"Source: {result.source.head_commit} @ {result.source.tree_digest} "
            f"({state})"
        )
    if result.policy is not None:
        status = "passed" if result.policy.ok else "failed"
        source = (
            result.policy.path
            if result.policy.source == "repository"
            else "built-in defaults"
        )
        print(f"[{status}] verification policy ({source})")
        for change in result.policy.changes:
            location = change.stage or "policy"
            print(f"  [{change.severity}] {location}: {change.message}")
        for requirement in result.policy.requirements:
            if requirement.status not in {"skipped", "not_configured"}:
                continue
            label = _verification_stage_label(requirement.stage)
            print(
                f"[{requirement.status}] {label} "
                f"({requirement.current.replace('_', ' ')})"
            )
    if result.check is not None:
        _render_check_result(result.check)
    if result.architecture is not None:
        status = "passed" if result.architecture.ok else "failed"
        print(
            f"[{status}] architecture "
            f"({len(result.architecture.diagnostics)} diagnostics, "
            f"{len(result.architecture.unresolved)} unresolved)"
        )
        for diagnostic in result.architecture.diagnostics:
            location = (
                f"{diagnostic.path}:{diagnostic.line}"
                if diagnostic.line is not None
                else diagnostic.path
            )
            print(f"  {location}  [{diagnostic.code}] {diagnostic.message}")
        for unresolved in result.architecture.unresolved:
            source = unresolved.source
            location = (
                f"{source.path}:{source.line}"
                if source.line is not None
                else source.path
            )
            print(f"  {location}  [{unresolved.code}] {unresolved.message}")
    if result.openapi is not None:
        status = "passed" if result.openapi.report.compatible else "failed"
        print(f"[{status}] OpenAPI compatibility ({result.openapi.report.status})")
        for change in result.openapi.report.changes:
            print(f"  [{change.severity}] {change.location}: {change.message}")
    if result.tools is not None:
        status = "passed" if result.tools.report.compatible else "failed"
        print(
            f"[{status}] application-tool compatibility ({result.tools.report.status})"
        )
        for change in result.tools.report.changes:
            print(f"  [{change.severity}] {change.location}: {change.message}")
    if result.jobs is not None:
        status = "passed" if result.jobs.report.compatible else "failed"
        print(f"[{status}] job compatibility ({result.jobs.report.status})")
        for change in result.jobs.report.changes:
            print(f"  [{change.severity}] {change.location}: {change.message}")
    if result.evaluations is not None:
        status = "passed" if result.evaluations.report.compatible else "failed"
        print(
            f"[{status}] evaluation-policy compatibility "
            f"({result.evaluations.report.status})"
        )
        for change in result.evaluations.report.changes:
            print(f"  [{change.severity}] {change.location}: {change.message}")
    if result.change_plan is not None:
        status = "passed" if result.change_plan.ok else "failed"
        print(
            f"[{status}] change plan {result.change_plan.plan.plan_id} "
            f"({result.change_plan.path})"
        )
        for check in result.change_plan.checks:
            if check.ok:
                continue
            print(f"  [{check.code}] {check.subject}: {check.message}")
    for error in result.errors:
        print(f"[failed] {error.stage}: {error.message}")
    summary = "passed" if result.ok else "failed"
    print()
    print(f"verify: {summary} in {result.duration_seconds:.2f}s")


def _verification_stage_label(stage: str) -> str:
    return {
        "check": "project checks",
        "architecture": "architecture",
        "openapi": "OpenAPI compatibility",
        "jobs": "job compatibility",
        "tools": "application-tool compatibility",
        "evaluations": "evaluation-policy compatibility",
    }[stage]


def _preflight(
    target: str,
    *,
    timeout: float | None,
    as_json: bool,
) -> int:
    try:
        with discard_preflight_output():
            group = load_preflight_group(Path.cwd(), target)
            result = asyncio.run(
                preflight_result(
                    Path.cwd(),
                    target,
                    group,
                    timeout=timeout,
                )
            )
    except (OperationError, ConfigurationError) as exc:
        return render_operation_error(
            operation="preflight",
            code=(
                "TENCHI_CLI_TARGET_LOAD_FAILED"
                if isinstance(exc, OperationError)
                else "TENCHI_CLI_CONFIGURATION_INVALID"
            ),
            message=(
                "Could not load the configured preflight target."
                if isinstance(exc, OperationError)
                else "The preflight configuration is invalid."
            ),
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi preflight: {exc}",
        )

    if as_json:
        print_agent_json("preflight", result.as_dict())
    else:
        for check in result.checks:
            description = f"  {check.description}" if check.description else ""
            failure = (
                f"  [{check.failure_code}]" if check.failure_code is not None else ""
            )
            print(
                f"[{check.status}] {check.name} "
                f"({check.duration_seconds:.2f}s){failure}{description}"
            )
        summary = "passed" if result.ok else "failed"
        passed = sum(check.status == "passed" for check in result.checks)
        print()
        print(
            f"preflight: {summary} ({passed}/{len(result.checks)} checks passed "
            f"in {result.duration_seconds:.2f}s)"
        )
    return 0 if result.ok else 1


def _routes(target: str, *, as_json: bool = False) -> int:
    try:
        with redirect_stdout(sys.stderr if as_json else sys.stdout):
            group = load_route_group(Path.cwd(), target)
    except OperationError as exc:
        return render_operation_error(
            operation="routes",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load the configured route target.",
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi routes: {exc}",
        )

    result = routes_result(Path.cwd(), group)
    if as_json:
        print_agent_json("routes", result.as_dict())
        return 0
    for line in format_routes(group):
        print(line)
    return 0


def _map_app(
    target: str,
    *,
    evaluations_target: str,
    tasks_target: str,
    jobs_target: str,
    tools_target: str,
    feature: str | None,
    kinds: Sequence[AppMapNodeKind] | None,
    impact: str | None,
    as_json: bool,
) -> int:
    output = sys.stderr if as_json else sys.stdout
    root = Path.cwd()
    try:
        with redirect_stdout(output):
            group = load_route_group(root, target)
            groups = load_optional_groups(
                root,
                tasks=tasks_target,
                jobs=jobs_target,
                tools=tools_target,
                evaluations=evaluations_target,
            )
    except OperationError as exc:
        return render_operation_error(
            operation="map",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load an application-map composition target.",
            details=None,
            as_json=as_json,
            human_message=f"tenchi map: {exc}",
        )

    with redirect_stdout(output):
        result = map_app(
            root,
            group,
            groups.tasks,
            groups.jobs,
            groups.tools,
            groups.evaluations,
        )
    if feature is not None:
        features = sorted(node.name for node in result.nodes if node.kind == "feature")
        if feature not in features:
            available = ", ".join(features) if features else "none"
            return render_operation_error(
                operation="map",
                code="TENCHI_CLI_SELECTION_NOT_FOUND",
                message="The requested application-map feature does not exist.",
                details={"feature": feature, "available_features": features},
                as_json=as_json,
                human_message=(
                    f"tenchi map: unknown feature {feature!r}; "
                    f"available features: {available}"
                ),
            )
    try:
        result = project_app_map(result, feature=feature, kinds=kinds, impact=impact)
    except MapSelectionError as exc:
        return render_operation_error(
            operation="map",
            code="TENCHI_CLI_SELECTION_NOT_FOUND",
            message=str(exc),
            details={"command": "tenchi map --json"},
            as_json=as_json,
            human_message=f"tenchi map: {exc}",
        )
    if as_json:
        print_agent_json("app_map", result.as_dict())
    else:
        print(format_app_map(result))
    return 0


def route_map(group: RouteGroup) -> list[dict[str, object]]:
    """The route table as data: one entry per bound route, stable keys."""
    result = routes_result(Path.cwd(), group)
    return [dict(entry) for entry in result.as_dict()["routes"]]


def _task_list(target: str, *, as_json: bool) -> int:
    try:
        with redirect_stdout(sys.stderr if as_json else sys.stdout):
            runner = load_task_runner(Path.cwd(), target)
            result = task_list_result(Path.cwd(), target, runner)
    except OperationError as exc:
        return render_operation_error(
            operation="task.list",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load the configured task target.",
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi task list: {exc}",
        )
    if as_json:
        print_agent_json("task_list", result.as_dict())
        return 0
    if not result.tasks:
        print("No operational tasks are registered.")
        return 0
    width = max(len(item.name) for item in result.tasks)
    for item in result.tasks:
        input_label = (
            "required"
            if item.input_required
            else "optional"
            if item.input_schema is not None
            else "none"
        )
        description = f"  {item.description}" if item.description else ""
        print(f"{item.name:<{width}}  input: {input_label}{description}")
    return 0


def _task_run(
    target: str,
    name: str,
    *,
    input_json: str | None,
    as_json: bool,
) -> int:
    try:
        # Application code owns ordinary stdout. Keep structured CLI stdout
        # exclusively machine-readable by moving task prints to stderr.
        with redirect_stdout(sys.stderr if as_json else sys.stdout):
            runner = load_task_runner(Path.cwd(), target)
            result = asyncio.run(
                task_run_result(
                    Path.cwd(),
                    target,
                    runner,
                    name=name,
                    input_json=input_json,
                )
            )
    except OperationError as exc:
        return render_operation_error(
            operation="task.run",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load the configured task target.",
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi task run: {exc}",
        )
    if as_json:
        print_agent_json("task_run", result.as_dict())
    elif result.ok:
        print(f"Task {name!r} completed in {result.duration_seconds:.2f}s")
        if result.output is not None:
            json.dump(result.output, sys.stdout, indent=2, sort_keys=True)
            print()
    else:
        assert result.error is not None
        fail(f"tenchi task run: [{result.error.code}] {result.error.message}")
        if result.error.details is not None:
            json.dump(result.error.details, sys.stderr, indent=2, sort_keys=True)
            print(file=sys.stderr)
    return 0 if result.ok else 1


def _mcp(
    *,
    root: str,
    routes: str,
    api_routes: str,
    preflight: str,
    evaluations: str,
    tasks: str,
    jobs: str,
    tools: str,
    allow_task_runs: bool,
    allow_evaluation_runs: bool,
    snapshot: str,
    job_snapshot: str,
    tool_snapshot: str,
    evaluation_snapshot: str,
    title: str | None,
    version: str | None,
    description: str | None,
    security_json: str | None,
) -> int:
    try:
        from ._mcp_server import McpServerOptions, run_mcp_server
    except ImportError as exc:
        if exc.name == "mcp" or (exc.name is not None and exc.name.startswith("mcp.")):
            fail(
                "tenchi mcp: MCP support is not installed; "
                'run: uv add --dev "tenchi[mcp]"'
            )
            return 1
        raise

    try:
        run_mcp_server(
            McpServerOptions(
                root=Path(root),
                routes=routes,
                api_routes=api_routes,
                preflight=preflight,
                evaluations=evaluations,
                tasks=tasks,
                jobs=jobs,
                tools=tools,
                allow_task_runs=allow_task_runs,
                allow_evaluation_runs=allow_evaluation_runs,
                snapshot=snapshot,
                job_snapshot=job_snapshot,
                tool_snapshot=tool_snapshot,
                evaluation_snapshot=evaluation_snapshot,
                title=title,
                version=version,
                description=description,
                security_json=security_json,
            )
        )
    except OperationError as exc:
        fail(f"tenchi mcp: {exc}")
        return 1
    return 0


def _dev(app_target: str, host: str, port: int, *, reload: bool) -> int:
    try:
        import uvicorn
    except ImportError:
        fail("tenchi dev: uvicorn is not installed; add it with: uv add --dev uvicorn")
        return 1

    print(f"Serving {app_target} on http://{host}:{port}")
    uvicorn.run(app_target, host=host, port=port, reload=reload, app_dir=".")
    return 0


def format_routes(group: RouteGroup) -> list[str]:
    """Format a route group as aligned ``METHOD PATH STATUS use_case`` rows."""
    rows: list[tuple[str, str, str, str]] = []
    for item in group:
        contract = item.contract
        use_case = f"{item.use_case.__module__}.{item.use_case.__qualname__}"
        if contract.errors:
            codes = ", ".join(d.code for d in contract.errors)
            use_case = f"{use_case}  [{codes}]"
        statuses = (
            ",".join(str(definition.status) for definition in contract.responses)
            if contract.responses
            else str(contract.status)
        )
        rows.append((contract.method, contract.path, statuses, use_case))

    if not rows:
        return ["no routes bound"]

    method_width = max(len(row[0]) for row in rows)
    path_width = max(len(row[1]) for row in rows)
    return [
        f"{method:<{method_width}}  {path:<{path_width}}  {status}  {use_case}"
        for method, path, status, use_case in rows
    ]


if __name__ == "__main__":
    raise SystemExit(main())
