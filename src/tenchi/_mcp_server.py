"""Optional MCP stdio adapter over Tenchi's renderer-independent operations."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable
from contextlib import redirect_stdout, suppress
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Annotated, Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import Annotations, ToolAnnotations
from pydantic import Field

from . import __version__
from ._app_map import MapSelectionError, map_app, project_app_map
from ._app_map_models import AppMapNodeKind, AppMapPayload
from ._capability_operations import make_capability_result
from ._checks import CheckCancelled, run_check
from ._cli_operations import (
    ContractLoadError,
    doctor_result,
    make_feature_result,
    make_use_case_result,
    openapi_defaults,
    routes_result,
)
from ._cli_results import (
    CheckPayload,
    CheckStepResult,
    DoctorPayload,
    EvaluationListPayload,
    EvaluationRunPayload,
    GeneratedArtifact,
    MakePayload,
    PreflightPayload,
    RoutesPayload,
    TaskListPayload,
    TaskRunPayload,
)
from ._composition import load_optional_groups
from ._evaluation_operations import (
    EvaluationDiffPayload,
    discard_evaluation_output,
    evaluation_diff_result,
    evaluation_list_result,
    evaluation_run_result,
    load_evaluation_runner,
)
from ._job_operations import (
    JobDiffPayload,
    JobListPayload,
    job_diff_result,
    job_list_result,
    load_job_group,
)
from ._openapi_operations import (
    OpenApiDiffPayload,
    OperationError,
    isolated_project_imports,
    load_route_group,
    openapi_diff_result,
    project_path,
    resolve_git_commit,
)
from ._preflight_operations import (
    discard_preflight_output,
    load_preflight_group,
    preflight_result,
)
from ._targets import (
    DEFAULT_API_ROUTES_TARGET,
    DEFAULT_EVALUATIONS_TARGET,
    DEFAULT_JOBS_TARGET,
    DEFAULT_PREFLIGHT_TARGET,
    DEFAULT_ROUTES_TARGET,
    DEFAULT_TASKS_TARGET,
    DEFAULT_TOOLS_TARGET,
    FeatureCapability,
)
from ._task_operations import (
    load_task_runner,
    task_list_result,
    task_run_result,
)
from ._tool_operations import (
    ToolDiffPayload,
    ToolListPayload,
    load_tool_group,
    tool_diff_result,
    tool_list_result,
)
from ._verify_operations import VerificationPayload, verification_result
from .errors import ConfigurationError

_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_CHECK_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)
_PREFLIGHT_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=True,
)
_TASK_RUN_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)
_EVALUATION_RUN_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)
type _CheckProgress = Callable[[int, int, CheckStepResult], None]


class _MissingTaskInput:
    pass


_MISSING_TASK_INPUT = _MissingTaskInput()


@dataclass(frozen=True, slots=True)
class McpServerOptions:
    """Fixed application boundary captured by one MCP server process."""

    root: Path
    routes: str = DEFAULT_ROUTES_TARGET
    api_routes: str = DEFAULT_API_ROUTES_TARGET
    preflight: str = DEFAULT_PREFLIGHT_TARGET
    evaluations: str = DEFAULT_EVALUATIONS_TARGET
    tasks: str = DEFAULT_TASKS_TARGET
    jobs: str = DEFAULT_JOBS_TARGET
    tools: str = DEFAULT_TOOLS_TARGET
    allow_task_runs: bool = False
    allow_evaluation_runs: bool = False
    snapshot: str = "openapi.json"
    job_snapshot: str = "jobs.json"
    tool_snapshot: str = "tools.json"
    evaluation_snapshot: str = "evaluations.json"
    title: str | None = None
    version: str | None = None
    description: str | None = None
    security_json: str | None = None


def build_mcp_server(options: McpServerOptions) -> MCPServer[dict[str, Any]]:
    """Build a Tenchi MCP server suitable for in-memory or stdio use."""
    root = options.root.resolve()
    if not (root / "app").is_dir():
        raise OperationError(
            f"app/ not found under {root}; choose a Tenchi application root"
        )
    project_path(root, options.snapshot)
    project_path(root, options.job_snapshot)
    project_path(root, options.tool_snapshot)
    project_path(root, options.evaluation_snapshot)
    operation_lock = asyncio.Lock()
    progress_tasks: set[asyncio.Task[None]] = set()
    module_names = tuple(
        target.partition(":")[0]
        for target in (
            options.routes,
            options.api_routes,
            options.preflight,
            options.evaluations,
            options.tasks,
            options.jobs,
            options.tools,
        )
    )

    def finish_progress(task: asyncio.Task[None]) -> None:
        progress_tasks.discard(task)
        if not task.cancelled():
            task.exception()

    server: MCPServer[dict[str, Any]] = MCPServer(
        "Tenchi",
        instructions=(
            "Inspect the project instructions first, map the affected feature, "
            "preview generated structure before editing, discover operational "
            "tasks before invoking one, validate source with check, run preflight "
            "only against the intended environment, discover evaluations before "
            "running an explicitly authorized evaluation, and compare OpenAPI before "
            "accepting a changed snapshot. Compare application tools before "
            "accepting a changed tool snapshot. Compare evaluation policy before "
            "accepting a changed evaluation snapshot. Compare durable job messages "
            "before accepting a changed job snapshot. Finish with verify against "
            "a historical Git ref. When contract-driven generation needs intent "
            "evidence, retain the previewed change-plan ID and pass its persisted "
            "path to verify. "
            "Tenchi MCP inspection and preview tools do not "
            "write application files; check and verify run project-owned "
            "validation commands."
        ),
        website_url="https://tenchi.io/mcp",
        version=__version__,
    )

    async def call[T](operation: Callable[[], T]) -> T:
        async with operation_lock:
            try:
                return await asyncio.to_thread(
                    _isolated_call,
                    root,
                    module_names,
                    operation,
                )
            except ContractLoadError as exc:
                raise ToolError("could not load the requested contract") from exc
            except ConfigurationError as exc:
                raise ToolError("project configuration is invalid") from exc
            except OperationError as exc:
                raise ToolError(str(exc)) from exc

    async def validation_call[T](
        ctx: Context[dict[str, Any]],
        operation: Callable[[Callable[[], bool], _CheckProgress], T],
        *,
        name: str,
    ) -> T:
        async with operation_lock:
            cancelled = Event()
            loop = asyncio.get_running_loop()

            def progress(index: int, total: int, step: CheckStepResult) -> None:
                def schedule() -> None:
                    task = asyncio.create_task(
                        ctx.report_progress(
                            progress=float(index),
                            total=float(total),
                            message=(
                                f"Completed {step.name} ({index}/{total}): "
                                f"{step.status}"
                            ),
                        )
                    )
                    progress_tasks.add(task)
                    task.add_done_callback(finish_progress)

                try:
                    loop.call_soon_threadsafe(schedule)
                except RuntimeError:
                    # A disconnected client may close the loop while the
                    # validation worker is finishing its active step.
                    return

            worker = asyncio.create_task(
                asyncio.to_thread(operation, cancelled.is_set, progress)
            )
            try:
                result = await asyncio.shield(worker)
                if progress_tasks:
                    await asyncio.gather(*tuple(progress_tasks), return_exceptions=True)
                return result
            except asyncio.CancelledError:
                cancelled.set()
                with suppress(CheckCancelled, OperationError):
                    await asyncio.shield(worker)
                raise
            except CheckCancelled as exc:
                raise ToolError(f"{name} was cancelled") from exc
            except OperationError as exc:
                raise ToolError(str(exc)) from exc

    @server.tool(
        name="app_map",
        description=(
            "Return Tenchi's deterministic, source-backed application graph. "
            "Select a feature or pass a node ID as impact. Filter by kinds last."
        ),
        annotations=_READ_ONLY,
    )
    async def app_map(  # pyright: ignore[reportUnusedFunction]
        feature: str | None = None,
        kinds: list[AppMapNodeKind] | None = None,
        impact: str | None = None,
    ) -> AppMapPayload:
        def operation() -> AppMapPayload:
            group = load_route_group(root, options.api_routes)
            groups = load_optional_groups(
                root,
                tasks=options.tasks,
                jobs=options.jobs,
                tools=options.tools,
                evaluations=options.evaluations,
            )
            result = map_app(
                root,
                group,
                groups.tasks,
                groups.jobs,
                groups.tools,
                groups.evaluations,
            )
            if feature is not None:
                available = sorted(
                    node.name for node in result.nodes if node.kind == "feature"
                )
                if feature not in available:
                    choices = ", ".join(available) if available else "none"
                    raise OperationError(
                        f"unknown feature {feature!r}; available features: {choices}"
                    )
            try:
                return project_app_map(
                    result, feature=feature, kinds=kinds, impact=impact
                ).as_dict()
            except MapSelectionError as exc:
                raise OperationError(str(exc)) from exc

        return await call(operation)

    @server.tool(
        name="routes",
        description=(
            "Return the versioned composed HTTP route table, including response "
            "statuses, errors, public access, metadata, limits, and use cases."
        ),
        annotations=_READ_ONLY,
    )
    async def routes() -> RoutesPayload:  # pyright: ignore[reportUnusedFunction]
        return await call(
            lambda: routes_result(
                root, load_route_group(root, options.routes)
            ).as_dict()
        )

    @server.tool(
        name="tools",
        description=(
            "Return the versioned manifest for registered application tools, "
            "including schemas, errors, and safety annotations."
        ),
        annotations=_READ_ONLY,
    )
    async def tools() -> ToolListPayload:  # pyright: ignore[reportUnusedFunction]
        return await call(
            lambda: tool_list_result(
                root,
                load_tool_group(root, options.tools),
            ).as_dict()
        )

    @server.tool(
        name="jobs",
        description=(
            "Return the versioned, payload-free manifest for durable background-job "
            "messages. Handler results and runtime payloads are not exposed."
        ),
        annotations=_READ_ONLY,
    )
    async def jobs() -> JobListPayload:  # pyright: ignore[reportUnusedFunction]
        return await call(
            lambda: job_list_result(
                root,
                load_job_group(root, options.jobs),
            ).as_dict()
        )

    @server.tool(
        name="doctor",
        description=(
            "Check Tenchi structure, dependency direction, wiring, and "
            "authorization consistency without changing files."
        ),
        annotations=_READ_ONLY,
    )
    async def doctor() -> DoctorPayload:  # pyright: ignore[reportUnusedFunction]
        return await call(lambda: doctor_result(root).as_dict())

    @server.tool(
        name="preflight",
        description=(
            "Run the application's read-only, timeout-bounded observations "
            "against the captured deployment environment. Results are redacted."
        ),
        annotations=_PREFLIGHT_ANNOTATIONS,
    )
    async def preflight(  # pyright: ignore[reportUnusedFunction]
        timeout_seconds: Annotated[float | None, Field(gt=0)] = None,
    ) -> PreflightPayload:
        async with operation_lock:
            try:
                with (
                    discard_preflight_output(),
                    isolated_project_imports(
                        root,
                        module_names=module_names,
                    ),
                ):
                    group = load_preflight_group(root, options.preflight)
                    return (
                        await preflight_result(
                            root,
                            options.preflight,
                            group,
                            timeout=timeout_seconds,
                        )
                    ).as_dict()
            except OperationError as exc:
                raise ToolError(str(exc)) from exc

    @server.tool(
        name="evaluation_list",
        description=(
            "List application-owned evaluation suites, case names, typed case "
            "schemas, metric thresholds, timeouts, and budgets without exposing "
            "case inputs or running evaluators."
        ),
        annotations=_READ_ONLY,
    )
    async def evaluation_list(  # pyright: ignore[reportUnusedFunction]
    ) -> EvaluationListPayload:
        async with operation_lock:
            try:
                with (
                    discard_evaluation_output(),
                    isolated_project_imports(
                        root,
                        module_names=module_names,
                    ),
                ):
                    runner = load_evaluation_runner(root, options.evaluations)
                    return evaluation_list_result(
                        root,
                        options.evaluations,
                        runner,
                    ).as_dict()
            except OperationError as exc:
                raise ToolError(str(exc)) from exc

    if options.allow_evaluation_runs:

        @server.tool(
            name="evaluation_run",
            description=(
                "Run one named application evaluation or every registered "
                "evaluation. This may call external models and spend the "
                "application's declared token or cost budget. Results never "
                "contain case inputs, prompts, model outputs, or exceptions."
            ),
            annotations=_EVALUATION_RUN_ANNOTATIONS,
        )
        async def evaluation_run(  # pyright: ignore[reportUnusedFunction]
            name: str | None = None,
            concurrency: Annotated[int | None, Field(gt=0)] = None,
            timeout_seconds: Annotated[float | None, Field(gt=0)] = None,
        ) -> EvaluationRunPayload:
            async with operation_lock:
                try:
                    with (
                        discard_evaluation_output(),
                        isolated_project_imports(
                            root,
                            module_names=module_names,
                        ),
                    ):
                        runner = load_evaluation_runner(root, options.evaluations)
                        return (
                            await evaluation_run_result(
                                root,
                                options.evaluations,
                                runner,
                                name=name,
                                concurrency=concurrency,
                                timeout=timeout_seconds,
                            )
                        ).as_dict()
                except OperationError as exc:
                    raise ToolError(str(exc)) from exc

    @server.tool(
        name="task_list",
        description=(
            "List registered operational tasks with their descriptions and "
            "validated input/output JSON Schemas. This never runs a task."
        ),
        annotations=_READ_ONLY,
    )
    async def task_list() -> TaskListPayload:  # pyright: ignore[reportUnusedFunction]
        return await call(
            lambda: task_list_result(
                root,
                options.tasks,
                load_task_runner(root, options.tasks),
            ).as_dict()
        )

    if options.allow_task_runs:

        @server.tool(
            name="task_run",
            description=(
                "Run one registered operational task with JSON-compatible "
                "input. Omit input when the task has no required input. "
                "This may change application state."
            ),
            annotations=_TASK_RUN_ANNOTATIONS,
        )
        async def task_run(  # pyright: ignore[reportUnusedFunction]
            name: str,
            input: Annotated[
                object,
                Field(default_factory=lambda: _MISSING_TASK_INPUT),
            ],
        ) -> TaskRunPayload:
            async with operation_lock:
                try:
                    with (
                        isolated_project_imports(
                            root,
                            module_names=module_names,
                        ),
                        redirect_stdout(sys.stderr),
                    ):
                        runner = load_task_runner(root, options.tasks)
                        return (
                            await task_run_result(
                                root,
                                options.tasks,
                                runner,
                                name=name,
                                input_json=None,
                                **(
                                    {"input": input}
                                    if input is not _MISSING_TASK_INPUT
                                    else {}
                                ),
                            )
                        ).as_dict()
                except OperationError as exc:
                    raise ToolError(str(exc)) from exc

    @server.tool(
        name="openapi_diff",
        description=(
            "Compare generated OpenAPI with a project snapshot or the same "
            "snapshot at a Git ref. Breaking and unknown changes are incompatible."
        ),
        annotations=_READ_ONLY,
    )
    async def openapi_diff(  # pyright: ignore[reportUnusedFunction]
        snapshot: str | None = None,
        ref: str | None = None,
    ) -> OpenApiDiffPayload:
        selected = options.snapshot if snapshot is None else snapshot

        def operation() -> OpenApiDiffPayload:
            project_path(root, selected)
            return openapi_diff_result(
                root,
                routes=options.api_routes,
                snapshot=Path(selected),
                ref=ref,
                title=options.title,
                version=options.version,
                description=options.description,
                security_json=options.security_json,
            ).as_dict()

        return await call(operation)

    @server.tool(
        name="jobs_diff",
        description=(
            "Compare durable background-job messages with a project snapshot or "
            "the same snapshot at a Git ref. Breaking and unknown changes are "
            "incompatible."
        ),
        annotations=_READ_ONLY,
    )
    async def jobs_diff(  # pyright: ignore[reportUnusedFunction]
        snapshot: str | None = None,
        ref: str | None = None,
        allow_missing_baseline: bool = False,
    ) -> JobDiffPayload:
        selected = options.job_snapshot if snapshot is None else snapshot

        def operation() -> JobDiffPayload:
            project_path(root, selected)
            return job_diff_result(
                root,
                jobs=options.jobs,
                snapshot=Path(selected),
                ref=ref,
                allow_missing_baseline=allow_missing_baseline,
            ).as_dict()

        return await call(operation)

    @server.tool(
        name="tools_diff",
        description=(
            "Compare registered application tools with a project snapshot or "
            "the same snapshot at a Git ref. Breaking and unknown changes are "
            "incompatible. A missing Git snapshot requires an explicit "
            "first-adoption override."
        ),
        annotations=_READ_ONLY,
    )
    async def tools_diff(  # pyright: ignore[reportUnusedFunction]
        snapshot: str | None = None,
        ref: str | None = None,
        allow_missing_baseline: bool = False,
    ) -> ToolDiffPayload:
        selected = options.tool_snapshot if snapshot is None else snapshot

        def operation() -> ToolDiffPayload:
            project_path(root, selected)
            return tool_diff_result(
                root,
                tools=options.tools,
                snapshot=Path(selected),
                ref=ref,
                allow_missing_baseline=allow_missing_baseline,
            ).as_dict()

        return await call(operation)

    @server.tool(
        name="evaluation_diff",
        description=(
            "Compare the payload-free evaluation policy with a project snapshot "
            "or the same snapshot at a Git ref. Weakened gates and unknown "
            "changes are incompatible. Missing Git snapshots require an explicit "
            "first-adoption override; evaluators are never run."
        ),
        annotations=_READ_ONLY,
    )
    async def evaluation_diff(  # pyright: ignore[reportUnusedFunction]
        snapshot: str | None = None,
        ref: str | None = None,
        allow_missing_baseline: bool = False,
    ) -> EvaluationDiffPayload:
        selected = options.evaluation_snapshot if snapshot is None else snapshot

        def operation() -> EvaluationDiffPayload:
            project_path(root, selected)
            with discard_evaluation_output():
                return evaluation_diff_result(
                    root,
                    evaluations=options.evaluations,
                    snapshot=Path(selected),
                    ref=ref,
                    allow_missing_baseline=allow_missing_baseline,
                ).as_dict()

        return await call(operation)

    @server.tool(
        name="make_preview",
        description=(
            "Preview a feature, use case, or application capability (jobs or tools). "
            "Feature previews include only explicitly selected capabilities "
            "(tasks, jobs, tools, evaluations). The result performs "
            "normal validation and lists files and wiring steps but never writes. "
            "For a use case, from_contract derives its exact boundary signature "
            "from a contract in the selected feature. Pass base_ref to include a "
            "content-addressed structural change plan in the result."
        ),
        annotations=_READ_ONLY,
    )
    async def make_preview(  # pyright: ignore[reportUnusedFunction]
        artifact: GeneratedArtifact,
        name: str,
        feature: str | None = None,
        from_contract: str | None = None,
        base_ref: str | None = None,
        capabilities: list[FeatureCapability] | None = None,
    ) -> MakePayload:
        if artifact != "feature" and capabilities is not None:
            raise ToolError("capabilities is only valid when artifact is 'feature'")
        if artifact in ("feature", "capability"):
            if feature is not None:
                raise ToolError(
                    f"feature must be omitted when artifact is {artifact!r}"
                )
            if from_contract is not None:
                raise ToolError(
                    f"from_contract must be omitted when artifact is {artifact!r}"
                )
            if base_ref is not None:
                raise ToolError(
                    f"base_ref must be omitted when artifact is {artifact!r}"
                )
            if artifact == "capability":
                return await call(
                    lambda: make_capability_result(
                        root, name=name, dry_run=True
                    ).as_dict()
                )
            return await call(
                lambda: make_feature_result(
                    root, name=name, dry_run=True, capabilities=capabilities or ()
                ).as_dict()
            )
        if feature is None:
            raise ToolError("feature is required when artifact is 'use-case'")
        if base_ref is not None and from_contract is None:
            raise ToolError("base_ref requires from_contract")

        def operation() -> MakePayload:
            baseline_commit = (
                resolve_git_commit(root, base_ref) if base_ref is not None else None
            )
            return make_use_case_result(
                root,
                feature=feature,
                name=name,
                dry_run=True,
                from_contract=from_contract,
                change_plan_baseline_ref=base_ref,
                change_plan_baseline_commit=baseline_commit,
            ).as_dict()

        return await call(operation)

    @server.tool(
        name="verify",
        description=(
            "Produce one versioned completion receipt by running the project "
            "checks, protected repository verification policy, strict "
            "application-map validation, and OpenAPI, "
            "job-message, application-tool, and evaluation-policy compatibility "
            "against an explicit Git ref. Missing job, tool, or evaluation "
            "snapshots require a first-adoption override unless their "
            "composition module was absent at the baseline. "
            "Project-owned commands run with their normal side effects; output "
            "is bounded and cancellation stops the active process."
        ),
        annotations=_CHECK_ANNOTATIONS,
    )
    async def verify(  # pyright: ignore[reportUnusedFunction]
        ctx: Context[dict[str, Any]],
        base_ref: str,
        timeout_seconds: Annotated[float, Field(gt=0, le=3600)] = 600.0,
        allow_missing_job_baseline: bool = False,
        allow_missing_tool_baseline: bool = False,
        allow_missing_evaluation_baseline: bool = False,
        change_plan: str | None = None,
    ) -> VerificationPayload:
        def operation(
            cancelled: Callable[[], bool],
            progress: _CheckProgress,
        ) -> VerificationPayload:
            project_path(root, options.snapshot)
            project_path(root, options.job_snapshot)
            project_path(root, options.tool_snapshot)
            project_path(root, options.evaluation_snapshot)
            if change_plan is not None:
                project_path(root, change_plan, label="change plan")
            return _isolated_call(
                root,
                module_names,
                lambda: verification_result(
                    root,
                    base_ref=base_ref,
                    routes=options.api_routes,
                    evaluations=options.evaluations,
                    tasks=options.tasks,
                    jobs=options.jobs,
                    tools=options.tools,
                    title=options.title,
                    version=options.version,
                    description=options.description,
                    snapshot=options.snapshot,
                    job_snapshot=options.job_snapshot,
                    tool_snapshot=options.tool_snapshot,
                    evaluation_snapshot=options.evaluation_snapshot,
                    allow_missing_job_baseline=allow_missing_job_baseline,
                    allow_missing_tool_baseline=allow_missing_tool_baseline,
                    allow_missing_evaluation_baseline=(
                        allow_missing_evaluation_baseline
                    ),
                    change_plan=change_plan,
                    security_json=options.security_json,
                    timeout_seconds=timeout_seconds,
                    cancelled=cancelled,
                    step_completed=progress,
                ).as_dict(),
            )

        return await validation_call(ctx, operation, name="verify")

    @server.tool(
        name="check",
        description=(
            "Validate the local verification policy, then run Ruff format, "
            "Ruff lint, Pyright, pytest, doctor, and the OpenAPI, "
            "job-message, application-tool, and evaluation-policy snapshot checks. "
            "Project-owned commands run "
            "with their normal side effects; output is bounded and cancellation "
            "stops the active process."
        ),
        annotations=_CHECK_ANNOTATIONS,
    )
    async def check(  # pyright: ignore[reportUnusedFunction]
        ctx: Context[dict[str, Any]],
        timeout_seconds: Annotated[float, Field(gt=0, le=3600)] = 600.0,
    ) -> CheckPayload:
        def operation(
            cancelled: Callable[[], bool],
            progress: _CheckProgress,
        ) -> CheckPayload:
            snapshot_path = project_path(root, options.snapshot)
            job_snapshot_path = project_path(root, options.job_snapshot)
            tool_snapshot_path = project_path(root, options.tool_snapshot)
            evaluation_snapshot_path = project_path(
                root,
                options.evaluation_snapshot,
            )
            title, version, description, security_json = openapi_defaults(
                root,
                routes=options.api_routes,
                title=options.title,
                version=options.version,
                description=options.description,
                security_json=options.security_json,
            )
            return _redirected_call(
                lambda: run_check(
                    root,
                    routes=options.api_routes,
                    title=title,
                    version=version,
                    description=description,
                    snapshot=str(snapshot_path),
                    evaluations=options.evaluations,
                    evaluation_snapshot=str(evaluation_snapshot_path),
                    jobs=options.jobs,
                    job_snapshot=str(job_snapshot_path),
                    tools=options.tools,
                    tool_snapshot=str(tool_snapshot_path),
                    security_json=security_json,
                    timeout_seconds=timeout_seconds,
                    cancelled=cancelled,
                    step_completed=progress,
                ).as_dict()
            )

        return await validation_call(ctx, operation, name="check")

    @server.resource(
        "tenchi://project/agents",
        name="Tenchi project instructions",
        description=(
            "Repository-local placement rules and the recommended Tenchi agent loop."
        ),
        mime_type="text/markdown",
        annotations=Annotations(audience=["assistant"], priority=1.0),
    )
    def project_agents() -> str:  # pyright: ignore[reportUnusedFunction]
        path = root / "AGENTS.md"
        try:
            resolved_path = path.resolve()
            resolved_path.relative_to(root)
            return resolved_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return _fallback_agent_instructions()
        except ValueError as exc:
            raise ResourceError(
                "AGENTS.md must stay inside the application root"
            ) from exc
        except (OSError, UnicodeError) as exc:
            raise ResourceError(f"could not read AGENTS.md: {exc}") from exc

    return server


def run_mcp_server(options: McpServerOptions) -> None:
    """Run a Tenchi MCP server over stdio until its client disconnects."""
    root = options.root.resolve()
    server = build_mcp_server(
        McpServerOptions(
            root=root,
            routes=options.routes,
            api_routes=options.api_routes,
            preflight=options.preflight,
            evaluations=options.evaluations,
            tasks=options.tasks,
            jobs=options.jobs,
            tools=options.tools,
            allow_task_runs=options.allow_task_runs,
            allow_evaluation_runs=options.allow_evaluation_runs,
            snapshot=options.snapshot,
            job_snapshot=options.job_snapshot,
            tool_snapshot=options.tool_snapshot,
            evaluation_snapshot=options.evaluation_snapshot,
            title=options.title,
            version=options.version,
            description=options.description,
            security_json=options.security_json,
        )
    )
    os.chdir(root)
    server.run(transport="stdio")


def _redirected_call[T](operation: Callable[[], T]) -> T:
    with redirect_stdout(sys.stderr):
        return operation()


def _isolated_call[T](
    root: Path, module_names: tuple[str, ...], operation: Callable[[], T]
) -> T:
    with isolated_project_imports(root, module_names=module_names):
        return _redirected_call(operation)


def _fallback_agent_instructions() -> str:
    return """# Tenchi project workflow

1. Run `app_map` for the affected feature and inspect diagnostics and unresolved
   relationships before editing. Use `impact` with a node ID for a focused
   follow-up map.
2. Use `make_preview` before creating framework-shaped files. When a use-case
   contract exists, pass `from_contract` to derive its boundary signature. Pass
   `base_ref` when the result should include a change plan, then retain its
   `plan_id` outside the edited worktree. Keep the generated test function name
   when replacing its body; the plan binds execution evidence to that target.
   For a feature, pass an explicit `capabilities` list to select optional files.
   Preview `artifact: "capability", name: "jobs"` or `name: "tools"` and
   follow its composition, snapshot, and verification-policy instructions.
3. Keep contracts at the boundary, behavior in async use cases, infrastructure
   behind protocols, and wiring explicit in the server composition root.
4. Run `check` after a coherent change. Fix missing `[verify]` entries for
   composed jobs, tools, and evaluations in `tenchi.toml`.
5. Run `preflight` only against the intended deployment environment.
6. Use `evaluation_list` before any separately authorized evaluation run.
7. Run `openapi_diff` before accepting a changed OpenAPI snapshot.
8. Run `jobs_diff` before accepting a changed durable job-message snapshot.
9. Run `tools_diff` before accepting a changed application-tool snapshot.
10. Run `evaluation_diff` before accepting a changed evaluation-policy snapshot.
   Missing historical snapshots require explicit human authorization for the
   one first-adoption comparison.
11. Run `verify` against the merge base, previous push, or previous release,
   passing the persisted `change_plan` path when one was accepted, and report
   its receipt. Resolve `tenchi.toml` policy failures instead of disabling a
   requirement to make the receipt pass.
12. Use `task_list` before any separately authorized operational task run.

Full guidance: https://tenchi.io/agents
"""
