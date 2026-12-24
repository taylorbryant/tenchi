"""Argument definitions and value parsers for the Tenchi CLI."""

from __future__ import annotations

import argparse
import math
from typing import cast

from ._app_map_models import AppMapNodeKind, app_map_node_kinds
from ._targets import (
    DEFAULT_API_ROUTES_TARGET,
    DEFAULT_APP_TARGET,
    DEFAULT_EVALUATIONS_TARGET,
    DEFAULT_JOBS_TARGET,
    DEFAULT_PREFLIGHT_TARGET,
    DEFAULT_ROUTES_TARGET,
    DEFAULT_TASKS_TARGET,
    DEFAULT_TOOLS_TARGET,
)
from .scaffold import ADOPTABLE_CAPABILITIES, OPTIONAL_CAPABILITIES


def _positive_float(value: str) -> float:
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return parsed


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be an integer greater than zero")
    return parsed


def _app_map_kind_list(value: str) -> tuple[AppMapNodeKind, ...]:
    raw_kinds = tuple(dict.fromkeys(item.strip() for item in value.split(",")))
    invalid = [item for item in raw_kinds if item not in app_map_node_kinds]
    if not raw_kinds or "" in raw_kinds or invalid:
        choices = ", ".join(app_map_node_kinds)
        received = invalid[0] if invalid else value
        raise argparse.ArgumentTypeError(
            f"unknown app-map node kind {received!r}; choose from: {choices}"
        )
    return tuple(cast(AppMapNodeKind, item) for item in raw_kinds)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tenchi",
        description="Contract-first, Python-native application framework.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    new_parser = subparsers.add_parser("new", help="Create a new Tenchi application")
    new_parser.add_argument("name", help="Application directory name, in snake_case")
    layout = new_parser.add_mutually_exclusive_group()
    layout.add_argument(
        "--with",
        dest="capabilities",
        action="append",
        default=[],
        choices=ADOPTABLE_CAPABILITIES,
        help="Add composition, snapshot, test, and policy. Repeat to combine.",
    )
    layout.add_argument(
        "--full",
        action="store_true",
        help=(
            "Also generate the job, task, tool, evaluation, and preflight "
            "composition modules, plus the snapshot, snapshot test, and "
            "tenchi.toml stage for jobs, tools, and evaluations"
        ),
    )

    make_parser = subparsers.add_parser(
        "make", help="Generate application code from conventions"
    )
    make_subparsers = make_parser.add_subparsers(dest="artifact", required=True)
    feature_parser = make_subparsers.add_parser(
        "feature", help="Generate a feature skeleton under app/features/"
    )
    feature_parser.add_argument("name", help="Feature name, in snake_case")
    feature_parser.add_argument(
        "--with",
        dest="capabilities",
        action="append",
        choices=OPTIONAL_CAPABILITIES,
        default=[],
        help="Include this optional feature module; repeat to select more",
    )
    capability_parser = make_subparsers.add_parser(
        "capability",
        help="Adopt an application capability without editing existing files",
    )
    capability_parser.add_argument(
        "name", choices=ADOPTABLE_CAPABILITIES, help="Capability to adopt"
    )
    use_case_parser = make_subparsers.add_parser(
        "use-case",
        help="Generate a use-case stub and test, optionally from a contract",
    )
    use_case_parser.add_argument("feature", help="Existing feature name")
    use_case_parser.add_argument("name", help="Use case name, in snake_case")
    use_case_parser.add_argument(
        "--from-contract",
        help=(
            "module:attribute of a contract in the feature's contracts module; "
            "generate its exact boundary signature"
        ),
    )
    use_case_parser.add_argument(
        "--plan",
        metavar="PATH",
        help="Write a structural change plan; requires --from-contract",
    )
    use_case_parser.add_argument(
        "--base-ref",
        default=None,
        metavar="REF",
        help="Git baseline captured by --plan (default: HEAD)",
    )
    for generator_parser in (feature_parser, use_case_parser, capability_parser):
        generator_parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview files and follow-up steps without writing",
        )
        generator_parser.add_argument(
            "--json",
            action="store_true",
            help="Emit a versioned machine-readable result",
        )

    routes_parser = subparsers.add_parser(
        "routes", help="Print the application's bound routes"
    )
    routes_parser.add_argument(
        "--routes",
        dest="target",
        default=DEFAULT_ROUTES_TARGET,
        help="module:attribute of the RouteGroup (default: %(default)s)",
    )
    routes_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the route table as JSON",
    )

    jobs_parser = subparsers.add_parser(
        "jobs",
        help="Print, write, check, or diff the durable job-message manifest",
    )
    jobs_parser.add_argument(
        "--jobs",
        dest="target",
        default=DEFAULT_JOBS_TARGET,
        help="module:attribute of the JobGroup (default: %(default)s)",
    )
    jobs_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a versioned machine-readable result",
    )
    jobs_mode = jobs_parser.add_mutually_exclusive_group()
    jobs_mode.add_argument(
        "--write",
        default=None,
        metavar="PATH",
        help="Write the canonical job-message snapshot",
    )
    jobs_mode.add_argument(
        "--check",
        default=None,
        metavar="PATH",
        help="Fail if this snapshot differs from the generated manifest",
    )
    jobs_mode.add_argument(
        "--diff",
        default=None,
        metavar="BASELINE",
        help="Classify changes from a baseline; fail on breaking or unknown changes",
    )
    jobs_mode.add_argument(
        "--diff-ref",
        default=None,
        metavar="REF",
        help="Classify changes from the snapshot committed at a Git ref",
    )
    jobs_parser.add_argument(
        "--snapshot",
        default=None,
        metavar="PATH",
        help="Snapshot path for --diff-ref (default: jobs.json)",
    )
    jobs_parser.add_argument(
        "--diff-format",
        choices=("text", "json"),
        default="text",
        help="Compatibility report format (default: %(default)s)",
    )
    jobs_parser.add_argument(
        "--allow-missing-baseline",
        action="store_true",
        help="Allow a missing Git snapshot during explicit first adoption",
    )

    tools_parser = subparsers.add_parser(
        "tools",
        help="Print, write, check, or diff the registered tool manifest",
    )
    tools_parser.add_argument(
        "--tools",
        dest="target",
        default=DEFAULT_TOOLS_TARGET,
        help="module:attribute of the ToolGroup (default: %(default)s)",
    )
    tools_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a versioned machine-readable result",
    )
    tools_mode = tools_parser.add_mutually_exclusive_group()
    tools_mode.add_argument(
        "--write",
        default=None,
        metavar="PATH",
        help="Write the canonical tool snapshot",
    )
    tools_mode.add_argument(
        "--check",
        default=None,
        metavar="PATH",
        help="Fail if this snapshot differs from the generated manifest",
    )
    tools_mode.add_argument(
        "--diff",
        default=None,
        metavar="BASELINE",
        help="Classify changes from a baseline; fail on breaking or unknown changes",
    )
    tools_mode.add_argument(
        "--diff-ref",
        default=None,
        metavar="REF",
        help="Classify changes from the snapshot committed at a Git ref",
    )
    tools_parser.add_argument(
        "--snapshot",
        default=None,
        metavar="PATH",
        help="Snapshot path for --diff-ref (default: tools.json)",
    )
    tools_parser.add_argument(
        "--diff-format",
        choices=("text", "json"),
        default="text",
        help="Compatibility report format (default: %(default)s)",
    )

    tools_parser.add_argument(
        "--allow-missing-baseline",
        action="store_true",
        help="Explicitly allow a missing Git snapshot during first adoption",
    )

    map_parser = subparsers.add_parser(
        "map", help="Build a deterministic, source-backed application graph"
    )
    map_parser.add_argument(
        "--routes",
        dest="target",
        default=DEFAULT_API_ROUTES_TARGET,
        help="module:attribute of the API RouteGroup (default: %(default)s)",
    )
    map_parser.add_argument(
        "--evaluations",
        default=DEFAULT_EVALUATIONS_TARGET,
        help="module:attribute of the EvaluationRunner (default: %(default)s)",
    )
    map_parser.add_argument(
        "--tasks",
        default=DEFAULT_TASKS_TARGET,
        help="module:attribute of the TaskRunner (default: %(default)s)",
    )
    map_parser.add_argument(
        "--jobs",
        default=DEFAULT_JOBS_TARGET,
        help="module:attribute of the JobGroup (default: %(default)s)",
    )
    map_parser.add_argument(
        "--tools",
        default=DEFAULT_TOOLS_TARGET,
        help="module:attribute of the ToolGroup (default: %(default)s)",
    )
    focus = map_parser.add_mutually_exclusive_group()
    focus.add_argument(
        "--impact",
        metavar="NODE_ID",
        help="Show relationships and related tests for a node ID from map --json",
    )
    focus.add_argument(
        "--feature",
        default=None,
        help="Project one feature and its directly related nodes",
    )
    map_parser.add_argument(
        "--kind",
        dest="kinds",
        default=None,
        type=_app_map_kind_list,
        metavar="KINDS",
        help="Comma-separated node kinds to include",
    )
    map_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the versioned application graph as JSON",
    )

    openapi_parser = subparsers.add_parser(
        "openapi",
        help="Print, write, check, or diff the application's OpenAPI document",
    )
    openapi_parser.add_argument(
        "--routes",
        dest="target",
        default=DEFAULT_API_ROUTES_TARGET,
        help="module:attribute of the RouteGroup (default: %(default)s)",
    )
    openapi_parser.add_argument(
        "--title",
        default=None,
        help="API title (default: discover OPENAPI_TITLE or use the directory name)",
    )
    openapi_parser.add_argument(
        "--version",
        default=None,
        help="API version (default: discover OPENAPI_VERSION or use 0.1.0)",
    )
    openapi_parser.add_argument(
        "--description",
        default=None,
        help="API description",
    )
    openapi_parser.add_argument(
        "--security",
        default=None,
        metavar="JSON",
        help="Security schemes as a JSON object",
    )
    openapi_mode = openapi_parser.add_mutually_exclusive_group()
    openapi_mode.add_argument(
        "--write",
        "--output",
        "-o",
        dest="write",
        default=None,
        help="Write a canonical snapshot (aliases: --output, -o)",
    )
    openapi_mode.add_argument(
        "--check",
        default=None,
        help="Fail if this snapshot differs from the generated document",
    )
    openapi_mode.add_argument(
        "--diff",
        default=None,
        metavar="BASELINE",
        help=("Classify changes from a baseline; fail on breaking or unknown changes"),
    )
    openapi_mode.add_argument(
        "--diff-ref",
        default=None,
        metavar="REF",
        help="Classify changes from the snapshot committed at a Git ref",
    )
    openapi_parser.add_argument(
        "--snapshot",
        default=None,
        metavar="PATH",
        help="Snapshot path for --diff-ref (default: openapi.json)",
    )
    openapi_parser.add_argument(
        "--diff-format",
        choices=("text", "json"),
        default="text",
        help="Compatibility report format (default: %(default)s)",
    )

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Check dependency direction and the prescribed structure",
    )
    doctor_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit versioned diagnostics as JSON",
    )

    check_parser = subparsers.add_parser(
        "check",
        help=(
            "Run formatting, lint, types, tests, doctor, and boundary snapshot checks"
        ),
    )
    check_parser.add_argument(
        "--routes",
        default=DEFAULT_API_ROUTES_TARGET,
        help="module:attribute of the API RouteGroup (default: %(default)s)",
    )
    check_parser.add_argument(
        "--title",
        default=None,
        help=(
            "OpenAPI title (default: literal OPENAPI_TITLE in the route module "
            "or the current directory name)"
        ),
    )
    check_parser.add_argument(
        "--version",
        default=None,
        help=(
            "OpenAPI version (default: literal OPENAPI_VERSION in the route module "
            "or 0.1.0)"
        ),
    )
    check_parser.add_argument(
        "--description",
        default=None,
        help=(
            "OpenAPI description (default: literal OPENAPI_DESCRIPTION in the "
            "route module)"
        ),
    )
    check_parser.add_argument(
        "--security",
        default=None,
        metavar="JSON",
        help="OpenAPI security schemes as a JSON object",
    )
    check_parser.add_argument(
        "--snapshot",
        default="openapi.json",
        help="OpenAPI snapshot to check (default: %(default)s)",
    )
    check_parser.add_argument(
        "--evaluations",
        default=DEFAULT_EVALUATIONS_TARGET,
        help="module:attribute of the EvaluationRunner (default: %(default)s)",
    )
    check_parser.add_argument(
        "--evaluation-snapshot",
        default="evaluations.json",
        help="Evaluation-policy snapshot to check (default: %(default)s)",
    )
    check_parser.add_argument(
        "--jobs",
        default=DEFAULT_JOBS_TARGET,
        help="module:attribute of the JobGroup (default: %(default)s)",
    )
    check_parser.add_argument(
        "--job-snapshot",
        default="jobs.json",
        help="Background-job snapshot to check (default: %(default)s)",
    )
    check_parser.add_argument(
        "--tools",
        default=DEFAULT_TOOLS_TARGET,
        help="module:attribute of the ToolGroup (default: %(default)s)",
    )
    check_parser.add_argument(
        "--tool-snapshot",
        default="tools.json",
        help="Application-tool snapshot to check (default: %(default)s)",
    )
    check_parser.add_argument(
        "--timeout",
        default=600.0,
        type=_positive_float,
        metavar="SECONDS",
        help="Per-step timeout (default: %(default)s)",
    )
    check_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a versioned result with bounded failure output",
    )

    verify_parser = subparsers.add_parser(
        "verify",
        help=(
            "Produce one receipt for policy, checks, architecture, and contract "
            "compatibility"
        ),
    )
    verify_parser.add_argument(
        "--base-ref",
        required=True,
        metavar="REF",
        help="Git ref containing the historical boundary snapshots",
    )
    verify_parser.add_argument(
        "--change-plan",
        default=None,
        metavar="PATH",
        help="Project-relative change plan whose structural intent must pass",
    )
    verify_parser.add_argument(
        "--routes",
        default=DEFAULT_API_ROUTES_TARGET,
        help="module:attribute of the API RouteGroup (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--evaluations",
        default=DEFAULT_EVALUATIONS_TARGET,
        help="module:attribute of the EvaluationRunner (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--tasks",
        default=DEFAULT_TASKS_TARGET,
        help="module:attribute of the TaskRunner (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--jobs",
        default=DEFAULT_JOBS_TARGET,
        help="module:attribute of the JobGroup (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--tools",
        default=DEFAULT_TOOLS_TARGET,
        help="module:attribute of the ToolGroup (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--title",
        default=None,
        help=(
            "OpenAPI title (default: literal OPENAPI_TITLE in the route module "
            "or the current directory name)"
        ),
    )
    verify_parser.add_argument(
        "--version",
        default=None,
        help=(
            "OpenAPI version (default: literal OPENAPI_VERSION in the route module "
            "or 0.1.0)"
        ),
    )
    verify_parser.add_argument(
        "--description",
        default=None,
        help=(
            "OpenAPI description (default: literal OPENAPI_DESCRIPTION in the "
            "route module)"
        ),
    )
    verify_parser.add_argument(
        "--security",
        default=None,
        metavar="JSON",
        help="OpenAPI security schemes as a JSON object",
    )
    verify_parser.add_argument(
        "--snapshot",
        default="openapi.json",
        help="Project-relative OpenAPI snapshot (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--job-snapshot",
        default="jobs.json",
        help="Project-relative background-job snapshot (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--tool-snapshot",
        default="tools.json",
        help="Project-relative application-tool snapshot (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--evaluation-snapshot",
        default="evaluations.json",
        help="Project-relative evaluation-policy snapshot (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--allow-missing-job-baseline",
        action="store_true",
        help=(
            "Explicitly allow a missing historical job snapshot during first adoption"
        ),
    )
    verify_parser.add_argument(
        "--allow-missing-tool-baseline",
        action="store_true",
        help=(
            "Explicitly allow a missing historical tool snapshot during first adoption"
        ),
    )
    verify_parser.add_argument(
        "--allow-missing-evaluation-baseline",
        action="store_true",
        help=(
            "Explicitly allow a missing historical evaluation snapshot during "
            "first adoption"
        ),
    )
    verify_parser.add_argument(
        "--timeout",
        default=600.0,
        type=_positive_float,
        metavar="SECONDS",
        help="Per-check-step timeout (default: %(default)s)",
    )
    verify_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit the versioned verification receipt",
    )

    preflight_parser = subparsers.add_parser(
        "preflight",
        help="Run read-only checks against the target environment",
    )
    preflight_parser.add_argument(
        "--preflight",
        dest="target",
        default=DEFAULT_PREFLIGHT_TARGET,
        help="module:attribute of the PreflightGroup (default: %(default)s)",
    )
    preflight_parser.add_argument(
        "--timeout",
        default=None,
        type=_positive_float,
        metavar="SECONDS",
        help="Cap each check's declared timeout",
    )
    preflight_parser.add_argument(
        "--json",
        action="store_true",
        help="Emit a versioned, redacted result",
    )

    evaluation_parser = subparsers.add_parser(
        "eval",
        help="Discover and run application-owned AI evaluations",
    )
    evaluation_subparsers = evaluation_parser.add_subparsers(
        dest="eval_command",
        required=True,
    )
    evaluation_list_parser = evaluation_subparsers.add_parser(
        "list",
        help="List registered evaluations without exposing case inputs",
    )
    evaluation_run_parser = evaluation_subparsers.add_parser(
        "run",
        help="Run one named evaluation or the complete registered group",
    )
    evaluation_snapshot_parser = evaluation_subparsers.add_parser(
        "snapshot",
        help="Print, write, check, or diff the evaluation-policy manifest",
    )
    evaluation_run_parser.add_argument(
        "name",
        nargs="?",
        default=None,
        help="Stable dotted evaluation name; omit to run every evaluation",
    )
    evaluation_run_parser.add_argument(
        "--concurrency",
        default=None,
        type=_positive_int,
        metavar="COUNT",
        help="Override the number of concurrently evaluated cases",
    )
    evaluation_run_parser.add_argument(
        "--timeout",
        default=None,
        type=_positive_float,
        metavar="SECONDS",
        help="Cap each case's declared timeout",
    )
    for operation_parser in (evaluation_list_parser, evaluation_run_parser):
        operation_parser.add_argument(
            "--evaluations",
            dest="target",
            default=DEFAULT_EVALUATIONS_TARGET,
            help=("module:attribute of the EvaluationRunner (default: %(default)s)"),
        )
        operation_parser.add_argument(
            "--json",
            action="store_true",
            help="Emit a versioned, payload-safe result",
        )
    evaluation_snapshot_parser.add_argument(
        "--evaluations",
        dest="target",
        default=DEFAULT_EVALUATIONS_TARGET,
        help="module:attribute of the EvaluationRunner (default: %(default)s)",
    )
    evaluation_snapshot_mode = evaluation_snapshot_parser.add_mutually_exclusive_group()
    evaluation_snapshot_mode.add_argument(
        "--write",
        default=None,
        metavar="PATH",
        help="Write the canonical evaluation-policy snapshot",
    )
    evaluation_snapshot_mode.add_argument(
        "--check",
        default=None,
        metavar="PATH",
        help="Fail if this snapshot differs from the generated manifest",
    )
    evaluation_snapshot_mode.add_argument(
        "--diff",
        default=None,
        metavar="BASELINE",
        help="Classify policy changes; fail on breaking or unknown changes",
    )
    evaluation_snapshot_mode.add_argument(
        "--diff-ref",
        default=None,
        metavar="REF",
        help="Classify policy changes from the snapshot committed at a Git ref",
    )
    evaluation_snapshot_parser.add_argument(
        "--snapshot",
        default=None,
        metavar="PATH",
        help="Snapshot path for --diff-ref (default: evaluations.json)",
    )
    evaluation_snapshot_parser.add_argument(
        "--diff-format",
        choices=("text", "json"),
        default="text",
        help="Compatibility report format (default: %(default)s)",
    )
    evaluation_snapshot_parser.add_argument(
        "--allow-missing-baseline",
        action="store_true",
        help=("Explicitly allow a missing --diff-ref snapshot during first adoption"),
    )

    task_parser = subparsers.add_parser(
        "task", help="Discover and run validated operational tasks"
    )
    task_subparsers = task_parser.add_subparsers(dest="task_command", required=True)
    task_list_parser = task_subparsers.add_parser(
        "list", help="List registered operational tasks and their contracts"
    )
    task_run_parser = task_subparsers.add_parser("run", help="Run one operational task")
    task_run_parser.add_argument("name", help="Stable dotted task name")
    task_run_parser.add_argument(
        "--input",
        default=None,
        metavar="JSON",
        help="Task input as JSON; omit for tasks without required input",
    )
    for operation_parser in (task_list_parser, task_run_parser):
        operation_parser.add_argument(
            "--tasks",
            dest="target",
            default=DEFAULT_TASKS_TARGET,
            help="module:attribute of the TaskRunner (default: %(default)s)",
        )
        operation_parser.add_argument(
            "--json",
            action="store_true",
            help="Emit a versioned machine-readable result",
        )

    mcp_parser = subparsers.add_parser(
        "mcp", help="Serve agent-readable Tenchi tools over MCP stdio"
    )
    mcp_parser.add_argument(
        "--root",
        default=".",
        help="Application root captured by every tool (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--routes",
        default=DEFAULT_ROUTES_TARGET,
        help="module:attribute used by the routes tool (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--api-routes",
        default=DEFAULT_API_ROUTES_TARGET,
        help=(
            "module:attribute used by app-map and OpenAPI tools (default: %(default)s)"
        ),
    )
    mcp_parser.add_argument(
        "--preflight",
        default=DEFAULT_PREFLIGHT_TARGET,
        help="module:attribute used by the preflight tool (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--evaluations",
        default=DEFAULT_EVALUATIONS_TARGET,
        help="module:attribute used by evaluation tools (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--tasks",
        default=DEFAULT_TASKS_TARGET,
        help="module:attribute used by task tools (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--jobs",
        default=DEFAULT_JOBS_TARGET,
        help="module:attribute used by the app-map tool (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--tools",
        default=DEFAULT_TOOLS_TARGET,
        help=(
            "module:attribute used by application-tool inspection "
            "(default: %(default)s)"
        ),
    )
    mcp_parser.add_argument(
        "--allow-task-runs",
        action="store_true",
        help="Expose the state-changing task_run tool (disabled by default)",
    )
    mcp_parser.add_argument(
        "--allow-evaluation-runs",
        action="store_true",
        help=("Expose the cost-bearing evaluation_run tool (disabled by default)"),
    )
    mcp_parser.add_argument(
        "--snapshot",
        default="openapi.json",
        help="Default project-relative OpenAPI baseline (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--job-snapshot",
        default="jobs.json",
        help="Default project-relative job baseline (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--tool-snapshot",
        default="tools.json",
        help="Default project-relative tool baseline (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--evaluation-snapshot",
        default="evaluations.json",
        help="Default project-relative evaluation baseline (default: %(default)s)",
    )
    mcp_parser.add_argument(
        "--title",
        default=None,
        help="OpenAPI title override (default: discover from the route module)",
    )
    mcp_parser.add_argument(
        "--version",
        default=None,
        help="OpenAPI version override (default: discover from the route module)",
    )
    mcp_parser.add_argument(
        "--description",
        default=None,
        help="OpenAPI description override (default: discover from the route module)",
    )
    mcp_parser.add_argument(
        "--security",
        default=None,
        metavar="JSON",
        help="OpenAPI security schemes as a JSON object",
    )

    dev_parser = subparsers.add_parser(
        "dev", help="Serve the application with uvicorn and reload"
    )
    dev_parser.add_argument(
        "--app",
        default=DEFAULT_APP_TARGET,
        help="module:attribute of the ASGI app (default: %(default)s)",
    )
    dev_parser.add_argument("--host", default="127.0.0.1")
    dev_parser.add_argument("--port", type=int, default=8000)
    dev_parser.add_argument(
        "--no-reload", action="store_true", help="Disable auto-reload"
    )

    return parser
