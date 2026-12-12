"""Build a deterministic, source-backed graph of a Tenchi application."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from ._app_map_discovery import (
    add_context_port_edges,
    add_import_edges,
    add_ownership_edges,
    add_use_case_port_edges,
    discover_adapters,
    discover_features,
    discover_source_nodes,
    read_modules,
    register_wired_adapters,
    route_bindings,
)
from ._app_map_models import (
    AppMapNode,
    AppMapNodeKind,
    AppMapResult,
    AppMapSource,
    ContractRecord,
    EvaluationRecord,
    GraphBuilder,
    JobRecord,
    TaskRecord,
    ToolRecord,
    app_map_node_kinds,
    summarize,
)
from ._app_map_runtime import (
    add_runtime_evaluations,
    add_runtime_jobs,
    add_runtime_routes,
    add_runtime_tasks,
    add_runtime_tools,
)
from ._cli_results import DiagnosticResult
from .doctor import run_doctor
from .evaluations import EvaluationGroup
from .jobs import JobGroup
from .routes import RouteGroup
from .tasks import TaskGroup
from .tools import ToolGroup


def map_app(
    root: Path,
    routes: RouteGroup,
    tasks: TaskGroup | None = None,
    jobs: JobGroup | None = None,
    tools: ToolGroup | None = None,
    evaluations: EvaluationGroup | None = None,
) -> AppMapResult:
    """Combine source structure with every registered application boundary."""
    resolved_root = root.resolve()
    builder = GraphBuilder()
    modules = read_modules(resolved_root, builder)
    contracts: dict[str, ContractRecord] = {}
    task_records: list[TaskRecord] = []
    job_records: list[JobRecord] = []
    tool_records: list[ToolRecord] = []
    evaluation_records: list[EvaluationRecord] = []

    discover_features(resolved_root, builder)
    discover_source_nodes(
        modules,
        builder,
        contracts,
        task_records,
        job_records,
        tool_records,
        evaluation_records,
    )
    discover_adapters(modules, builder)
    register_wired_adapters(modules, builder)
    add_ownership_edges(builder)
    add_import_edges(modules, builder)
    context_fields = add_context_port_edges(modules, builder)
    add_use_case_port_edges(modules, builder, context_fields)
    bindings = route_bindings(modules)
    add_runtime_routes(routes, builder, contracts, bindings, resolved_root)
    if tasks is not None:
        add_runtime_tasks(tasks, builder, task_records, resolved_root)
    if jobs is not None:
        add_runtime_jobs(jobs, builder, job_records, resolved_root)
    if tools is not None:
        add_runtime_tools(tools, builder, tool_records, resolved_root)
    if evaluations is not None:
        add_runtime_evaluations(
            evaluations,
            builder,
            evaluation_records,
            resolved_root,
        )

    diagnostics = tuple(
        sorted(
            (
                DiagnosticResult(
                    code=finding.code,
                    severity="error",
                    message=finding.message,
                    path=finding.path,
                    line=finding.line or None,
                )
                for finding in run_doctor(resolved_root)
            ),
            key=lambda item: (item.path, item.line or 0, item.code, item.message),
        )
    )
    nodes = tuple(sorted(builder.nodes.values(), key=lambda node: (node.kind, node.id)))
    edges = tuple(
        sorted(
            builder.edges.values(),
            key=lambda edge: (
                edge.kind,
                edge.source,
                edge.target,
                edge.evidence.path,
                edge.evidence.line or 0,
            ),
        )
    )
    unresolved = tuple(
        sorted(
            builder.unresolved,
            key=lambda item: (
                item.source.path,
                item.source.line or 0,
                item.code,
                item.message,
            ),
        )
    )
    return AppMapResult(
        root=str(resolved_root),
        summary=summarize(nodes, diagnostics, unresolved),
        nodes=nodes,
        edges=edges,
        diagnostics=diagnostics,
        unresolved=unresolved,
    )


def project_app_map(
    result: AppMapResult,
    *,
    feature: str | None = None,
    kinds: Sequence[AppMapNodeKind] | None = None,
) -> AppMapResult:
    """Return a deterministic feature and/or node-kind projection."""
    selected_ids = {node.id for node in result.nodes}
    if feature is not None:
        selected_ids = {
            node.id
            for node in result.nodes
            if node.feature == feature
            or (node.kind == "feature" and node.name == feature)
        }
        directly_related = set(selected_ids)
        for edge in result.edges:
            if edge.source in selected_ids or edge.target in selected_ids:
                directly_related.add(edge.source)
                directly_related.add(edge.target)
        selected_ids = directly_related
    if kinds is not None:
        selected_kinds = set(kinds)
        selected_ids = {
            node.id
            for node in result.nodes
            if node.id in selected_ids and node.kind in selected_kinds
        }

    nodes = tuple(node for node in result.nodes if node.id in selected_ids)
    edges = tuple(
        edge
        for edge in result.edges
        if edge.source in selected_ids and edge.target in selected_ids
    )
    if feature is None:
        diagnostics = result.diagnostics
        unresolved = result.unresolved
    else:
        prefix = f"app/features/{feature}/"
        selected_source_paths = {node.source.path for node in nodes}
        diagnostics = tuple(
            item
            for item in result.diagnostics
            if item.path.startswith(prefix) or item.path in selected_source_paths
        )
        unresolved = tuple(
            item
            for item in result.unresolved
            if item.source.path.startswith(prefix)
            or item.source.path in selected_source_paths
        )
    return AppMapResult(
        root=result.root,
        summary=summarize(nodes, diagnostics, unresolved),
        nodes=nodes,
        edges=edges,
        diagnostics=diagnostics,
        unresolved=unresolved,
    )


def format_app_map(result: AppMapResult) -> str:
    """Render a concise terminal view of an application graph."""
    summary = result.summary
    lines = [
        "Tenchi app map",
        f"Root: {result.root}",
        (
            "Summary: "
            f"{summary.features} features, {summary.contracts} contracts, "
            f"{summary.routes} routes, {summary.use_cases} use cases, "
            f"{summary.jobs} jobs, {summary.tasks} tasks, "
            f"{summary.tools} tools, {summary.evaluations} evaluations, "
            f"{summary.ports} ports, {summary.adapters} adapters, "
            f"{len(result.edges)} relationships"
        ),
    ]
    grouped: dict[AppMapNodeKind, list[AppMapNode]] = defaultdict(list)
    for node in result.nodes:
        grouped[node.kind].append(node)
    for kind in app_map_node_kinds:
        nodes = grouped.get(kind)
        if not nodes:
            continue
        lines.extend(("", f"{kind}:"))
        for node in nodes:
            location = _format_source(node.source)
            feature = f" [{node.feature}]" if node.feature is not None else ""
            lines.append(
                f"  {node.name}{feature} ({node.status})"
                f"{f' — {location}' if location else ''}"
            )
    if result.edges:
        lines.extend(("", "relationships:"))
        for edge in result.edges:
            lines.append(
                f"  {edge.source} --{edge.kind}--> {edge.target} "
                f"[{edge.confidence}] — {_format_source(edge.evidence)}"
            )
    if result.diagnostics:
        lines.extend(("", "Diagnostics:"))
        lines.extend(
            f"  [{item.code}] {item.message} ({item.path}"
            f"{f':{item.line}' if item.line is not None else ''})"
            for item in result.diagnostics
        )
    if result.unresolved:
        lines.extend(("", "Unresolved:"))
        lines.extend(
            f"  [{item.code}] {item.message} ({_format_source(item.source)})"
            for item in result.unresolved
        )
    return "\n".join(lines)


def _format_source(source: AppMapSource) -> str:
    if source.line is not None:
        return f"{source.path}:{source.line}"
    return source.path
