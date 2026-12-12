"""Match registered application boundaries to their source declarations."""

from __future__ import annotations

import inspect
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from ._app_map_models import (
    AppMapEdge,
    AppMapNode,
    AppMapSource,
    ContractRecord,
    EvaluationRecord,
    GraphBuilder,
    JobRecord,
    RouteBinding,
    SymbolRef,
    TaskRecord,
    ToolRecord,
    feature_id,
    node_details,
    node_feature,
)
from ._app_map_syntax import feature_for_path
from .contracts import Contract
from .evaluations import Evaluation, EvaluationGroup
from .jobs import Job, JobGroup, JobHandler
from .routes import Route, RouteGroup
from .tasks import Task, TaskGroup
from .tools import Tool, ToolBinding, ToolGroup


def add_runtime_routes(
    routes: RouteGroup,
    builder: GraphBuilder,
    contracts: Mapping[str, ContractRecord],
    bindings: Sequence[RouteBinding],
    root: Path,
) -> None:
    duplicate_counts: dict[str, int] = defaultdict(int)
    for item in routes:
        use_case_ref = _callable_reference(item)
        use_case_id = (
            builder.symbol_nodes.get((use_case_ref.module, use_case_ref.symbol))
            if use_case_ref is not None and use_case_ref.symbol is not None
            else None
        )
        binding = _matching_binding(item, use_case_ref, bindings, contracts, builder)
        contract_id = _contract_id_for_route(item, binding, contracts, builder)
        source = (
            binding.source
            if binding is not None
            else _route_fallback_source(item, root)
        )
        base_id = f"route:{item.contract.method} {item.contract.path}"
        duplicate_counts[base_id] += 1
        route_id = (
            base_id
            if duplicate_counts[base_id] == 1
            else f"{base_id}#{duplicate_counts[base_id]}"
        )
        feature = node_feature(contract_id, builder) or node_feature(
            use_case_id, builder
        )
        statuses = _contract_statuses(item.contract)
        builder.add_node(
            AppMapNode(
                id=route_id,
                kind="route",
                name=f"{item.contract.method} {item.contract.path}",
                source=source,
                status="registered",
                feature=feature,
                details=node_details(
                    method=item.contract.method,
                    path=item.contract.path,
                    contract_name=item.contract.name,
                    statuses=statuses,
                    public=item.contract.public,
                    webhook=item.contract.webhook,
                    idempotency_key=item.contract.idempotency_key,
                    call_kwargs=item.call_kwargs,
                ),
            )
        )
        if feature is not None:
            builder.add_edge(
                AppMapEdge(
                    kind="owns",
                    source=feature_id(feature),
                    target=route_id,
                    evidence=source,
                    confidence="exact",
                )
            )
        if contract_id is None:
            builder.add_unresolved(
                "TENCHI_MAP_CONTRACT_SOURCE_UNRESOLVED",
                f"could not locate the declaration for {item.contract.name}",
                source,
            )
        else:
            record = contracts.get(contract_id)
            if record is not None:
                declared_contract = _declared_contract(record, item.contract)
                builder.update_details(
                    contract_id,
                    node_details(
                        export_name=record.symbol,
                        method=declared_contract.method,
                        path=declared_contract.path,
                        statuses=_contract_statuses(declared_contract),
                        public=declared_contract.public,
                        webhook=declared_contract.webhook,
                        idempotency_key=declared_contract.idempotency_key,
                        tags=declared_contract.tags,
                    ),
                )
            builder.register(contract_id)
            builder.add_edge(
                AppMapEdge(
                    kind="binds",
                    source=route_id,
                    target=contract_id,
                    evidence=source,
                    confidence="exact" if binding is not None else "inferred",
                )
            )
        if use_case_id is None:
            builder.add_unresolved(
                "TENCHI_MAP_USE_CASE_SOURCE_UNRESOLVED",
                f"could not locate the use case for {item.contract.name}",
                source,
            )
        else:
            builder.register(use_case_id)
            builder.add_edge(
                AppMapEdge(
                    kind="binds",
                    source=route_id,
                    target=use_case_id,
                    evidence=source,
                    confidence="exact",
                )
            )


def add_runtime_tasks(
    tasks: TaskGroup,
    builder: GraphBuilder,
    records: Sequence[TaskRecord],
    root: Path,
) -> None:
    for item in tasks:
        use_case_ref = _task_callable_reference(item)
        use_case_id = (
            builder.symbol_nodes.get((use_case_ref.module, use_case_ref.symbol))
            if use_case_ref is not None and use_case_ref.symbol is not None
            else None
        )
        candidates = [
            record
            for record in records
            if record.name == item.name
            and (record.use_case is None or record.use_case == use_case_ref)
        ]
        record = candidates[0] if len(candidates) == 1 else None
        node_id = record.node_id if record is not None else f"task:{item.name}"
        source = (
            record.source if record is not None else _task_fallback_source(item, root)
        )
        feature = (
            builder.nodes[record.node_id].feature
            if record is not None and record.node_id in builder.nodes
            else node_feature(use_case_id, builder)
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="task",
                name=item.name,
                source=source,
                status="registered",
                feature=feature,
                details=node_details(
                    export_name=record.symbol if record is not None else None,
                    description=item.description,
                    input_required=item.request_required,
                ),
            )
        )
        if feature is not None:
            builder.add_edge(
                AppMapEdge(
                    kind="owns",
                    source=feature_id(feature),
                    target=node_id,
                    evidence=source,
                    confidence="exact",
                )
            )
        if use_case_id is None:
            builder.add_unresolved(
                "TENCHI_MAP_TASK_USE_CASE_SOURCE_UNRESOLVED",
                f"could not locate the use case for task {item.name!r}",
                source,
            )
            continue
        builder.register(use_case_id)
        builder.add_edge(
            AppMapEdge(
                kind="binds",
                source=node_id,
                target=use_case_id,
                evidence=source,
                confidence="exact",
            )
        )


def add_runtime_jobs(
    jobs: JobGroup,
    builder: GraphBuilder,
    records: Sequence[JobRecord],
    root: Path,
) -> None:
    for handler in jobs:
        declaration = handler.job
        use_case_ref = _job_callable_reference(handler)
        use_case_id = (
            builder.symbol_nodes.get((use_case_ref.module, use_case_ref.symbol))
            if use_case_ref is not None and use_case_ref.symbol is not None
            else None
        )
        identity_matches = [
            record for record in records if _job_record_value(record) is declaration
        ]
        name_matches = [record for record in records if record.name == declaration.name]
        record = (
            identity_matches[0]
            if len(identity_matches) == 1
            else name_matches[0]
            if len(name_matches) == 1
            else None
        )
        node_id = record.node_id if record is not None else f"job:{declaration.name}"
        source = (
            record.source if record is not None else _job_fallback_source(handler, root)
        )
        feature = (
            builder.nodes[record.node_id].feature
            if record is not None and record.node_id in builder.nodes
            else node_feature(use_case_id, builder)
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="job",
                name=declaration.name,
                source=source,
                status="registered",
                feature=feature,
                details=node_details(
                    export_name=record.symbol if record is not None else None,
                    description=declaration.description,
                ),
            )
        )
        if feature is not None:
            builder.add_edge(
                AppMapEdge(
                    kind="owns",
                    source=feature_id(feature),
                    target=node_id,
                    evidence=source,
                    confidence="exact",
                )
            )
        if use_case_id is None:
            builder.add_unresolved(
                "TENCHI_MAP_JOB_USE_CASE_SOURCE_UNRESOLVED",
                f"could not locate the handler use case for job {declaration.name!r}",
                source,
            )
            continue
        builder.register(use_case_id)
        builder.add_edge(
            AppMapEdge(
                kind="binds",
                source=node_id,
                target=use_case_id,
                evidence=source,
                confidence="exact",
            )
        )


def add_runtime_tools(
    tools: ToolGroup,
    builder: GraphBuilder,
    records: Sequence[ToolRecord],
    root: Path,
) -> None:
    for handler in tools:
        declaration = handler.tool
        use_case_ref = _tool_callable_reference(handler)
        use_case_id = (
            builder.symbol_nodes.get((use_case_ref.module, use_case_ref.symbol))
            if use_case_ref is not None and use_case_ref.symbol is not None
            else None
        )
        identity_matches = [
            record for record in records if _tool_record_value(record) is declaration
        ]
        name_matches = [record for record in records if record.name == declaration.name]
        record = (
            identity_matches[0]
            if len(identity_matches) == 1
            else name_matches[0]
            if len(name_matches) == 1
            else None
        )
        node_id = record.node_id if record is not None else f"tool:{declaration.name}"
        source = (
            record.source
            if record is not None
            else _tool_fallback_source(handler, root)
        )
        feature = (
            builder.nodes[record.node_id].feature
            if record is not None and record.node_id in builder.nodes
            else node_feature(use_case_id, builder)
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="tool",
                name=declaration.name,
                source=source,
                status="registered",
                feature=feature,
                details=node_details(
                    export_name=record.symbol if record is not None else None,
                    description=declaration.description,
                    input_required=declaration.request is not None,
                    errors=tuple(error.code for error in declaration.errors),
                    read_only=declaration.read_only,
                    destructive=declaration.destructive,
                    idempotent=declaration.idempotent,
                    open_world=declaration.open_world,
                ),
            )
        )
        if feature is not None:
            builder.add_edge(
                AppMapEdge(
                    kind="owns",
                    source=feature_id(feature),
                    target=node_id,
                    evidence=source,
                    confidence="exact",
                )
            )
        if use_case_id is None:
            builder.add_unresolved(
                "TENCHI_MAP_TOOL_USE_CASE_SOURCE_UNRESOLVED",
                f"could not locate the use case for tool {declaration.name!r}",
                source,
            )
            continue
        builder.register(use_case_id)
        builder.add_edge(
            AppMapEdge(
                kind="binds",
                source=node_id,
                target=use_case_id,
                evidence=source,
                confidence="exact",
            )
        )


def add_runtime_evaluations(
    evaluations: EvaluationGroup,
    builder: GraphBuilder,
    records: Sequence[EvaluationRecord],
    root: Path,
) -> None:
    for declared in evaluations:
        identity_matches = [
            record for record in records if _evaluation_record_value(record) is declared
        ]
        name_matches = [record for record in records if record.name == declared.name]
        record = (
            identity_matches[0]
            if len(identity_matches) == 1
            else name_matches[0]
            if len(name_matches) == 1
            else None
        )
        node_id = (
            record.node_id if record is not None else f"evaluation:{declared.name}"
        )
        source = (
            record.source
            if record is not None
            else _evaluation_fallback_source(declared, root)
        )
        feature = (
            builder.nodes[record.node_id].feature
            if record is not None and record.node_id in builder.nodes
            else feature_for_path(Path(source.path))
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="evaluation",
                name=declared.name,
                source=source,
                status="registered",
                feature=feature,
                details=node_details(
                    export_name=record.symbol if record is not None else None,
                    description=declared.description,
                    kind=declared.kind,
                    case_count=len(declared.cases),
                    metrics=tuple(metric.name for metric in declared.metrics),
                    timeout=declared.timeout,
                    max_tokens=declared.max_tokens,
                    max_cost_usd=declared.max_cost_usd,
                ),
            )
        )
        if feature is not None:
            builder.add_edge(
                AppMapEdge(
                    kind="owns",
                    source=feature_id(feature),
                    target=node_id,
                    evidence=source,
                    confidence="exact",
                )
            )


def _matching_binding(
    route: Route,
    use_case: SymbolRef | None,
    bindings: Sequence[RouteBinding],
    contracts: Mapping[str, ContractRecord],
    builder: GraphBuilder,
) -> RouteBinding | None:
    if use_case is None:
        return None
    candidates = [binding for binding in bindings if binding.use_case == use_case]
    matching: list[RouteBinding] = []
    for binding in candidates:
        if binding.contract is None or binding.contract.symbol is None:
            continue
        node_id = builder.symbol_nodes.get(
            (binding.contract.module, binding.contract.symbol)
        )
        record = contracts.get(node_id or "")
        if record is not None and _contract_record_matches(record, route.contract):
            matching.append(binding)
    if len(matching) == 1:
        return matching[0]
    return candidates[0] if len(candidates) == 1 else None


def _contract_id_for_route(
    route: Route,
    binding: RouteBinding | None,
    contracts: Mapping[str, ContractRecord],
    builder: GraphBuilder,
) -> str | None:
    if binding is not None and binding.contract is not None:
        reference = binding.contract
        if reference.symbol is not None:
            node_id = builder.symbol_nodes.get((reference.module, reference.symbol))
            if node_id is not None:
                return node_id
    identity_matches: list[str] = []
    for record in contracts.values():
        module = sys.modules.get(record.module)
        if (
            module is not None
            and getattr(module, record.symbol, None) is route.contract
        ):
            identity_matches.append(record.node_id)
    if len(identity_matches) == 1:
        return identity_matches[0]
    matches = [
        record.node_id
        for record in contracts.values()
        if _contract_record_matches(record, route.contract)
    ]
    return matches[0] if len(matches) == 1 else None


def _contract_record_matches(
    record: ContractRecord, contract: Contract[object, object]
) -> bool:
    if record.method is not None and record.method != contract.method:
        return False
    if record.contract_name is not None and record.contract_name == contract.name:
        return True
    return record.path is not None and contract.path.endswith(record.path)


def _declared_contract(
    record: ContractRecord,
    fallback: Contract[object, object],
) -> Contract[object, object]:
    module = sys.modules.get(record.module)
    candidate = getattr(module, record.symbol, None) if module is not None else None
    if isinstance(candidate, Contract):
        return cast(Contract[object, object], candidate)
    return fallback


def _contract_statuses(contract: Contract[object, object]) -> tuple[int, ...]:
    return tuple(definition.status for definition in contract.responses) or (
        contract.status,
    )


def _callable_reference(route: Route) -> SymbolRef | None:
    value = inspect.unwrap(route.use_case)
    module = getattr(value, "__module__", None)
    name = getattr(value, "__name__", None)
    if isinstance(module, str) and isinstance(name, str):
        return SymbolRef(module=module, symbol=name)
    return None


def _task_callable_reference(item: Task) -> SymbolRef | None:
    value = inspect.unwrap(item.use_case)
    module = getattr(value, "__module__", None)
    name = getattr(value, "__name__", None)
    if isinstance(module, str) and isinstance(name, str):
        return SymbolRef(module=module, symbol=name)
    return None


def _job_callable_reference(item: JobHandler[Any, Any]) -> SymbolRef | None:
    value = inspect.unwrap(item.use_case)
    module = getattr(value, "__module__", None)
    name = getattr(value, "__name__", None)
    if isinstance(module, str) and isinstance(name, str):
        return SymbolRef(module=module, symbol=name)
    return None


def _tool_callable_reference(item: ToolBinding[Any, Any]) -> SymbolRef | None:
    value = inspect.unwrap(item.use_case)
    module = getattr(value, "__module__", None)
    name = getattr(value, "__name__", None)
    if isinstance(module, str) and isinstance(name, str):
        return SymbolRef(module=module, symbol=name)
    return None


def _job_record_value(record: JobRecord) -> Job[Any, Any] | None:
    module = sys.modules.get(record.module)
    candidate = getattr(module, record.symbol, None) if module is not None else None
    return cast(Job[Any, Any], candidate) if isinstance(candidate, Job) else None


def _tool_record_value(record: ToolRecord) -> Tool[Any, Any] | None:
    module = sys.modules.get(record.module)
    candidate = getattr(module, record.symbol, None) if module is not None else None
    return cast(Tool[Any, Any], candidate) if isinstance(candidate, Tool) else None


def _evaluation_record_value(
    record: EvaluationRecord,
) -> Evaluation[Any, Any] | None:
    module = sys.modules.get(record.module)
    candidate = getattr(module, record.symbol, None) if module is not None else None
    return (
        cast(Evaluation[Any, Any], candidate)
        if isinstance(candidate, Evaluation)
        else None
    )


def _route_fallback_source(route: Route, root: Path) -> AppMapSource:
    value = inspect.unwrap(route.use_case)
    try:
        path = inspect.getsourcefile(value)
        _, line = inspect.getsourcelines(value)
    except (OSError, TypeError):
        return AppMapSource(path="<runtime>")
    if path is None:
        return AppMapSource(path="<runtime>", line=line)
    try:
        relative = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        relative = path
    return AppMapSource(
        path=relative, line=line, symbol=getattr(value, "__name__", None)
    )


def _task_fallback_source(item: Task, root: Path) -> AppMapSource:
    value = inspect.unwrap(item.use_case)
    try:
        path = inspect.getsourcefile(value)
        _, line = inspect.getsourcelines(value)
    except (OSError, TypeError):
        return AppMapSource(path="<runtime>")
    if path is None:
        return AppMapSource(path="<runtime>", line=line)
    try:
        relative = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        relative = path
    return AppMapSource(
        path=relative,
        line=line,
        symbol=getattr(value, "__name__", None),
    )


def _job_fallback_source(
    item: JobHandler[Any, Any],
    root: Path,
) -> AppMapSource:
    value = inspect.unwrap(item.use_case)
    try:
        path = inspect.getsourcefile(value)
        _, line = inspect.getsourcelines(value)
    except (OSError, TypeError):
        return AppMapSource(path="<runtime>")
    if path is None:
        return AppMapSource(path="<runtime>", line=line)
    try:
        relative = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        relative = path
    return AppMapSource(
        path=relative,
        line=line,
        symbol=getattr(value, "__name__", None),
    )


def _tool_fallback_source(
    item: ToolBinding[Any, Any],
    root: Path,
) -> AppMapSource:
    value = inspect.unwrap(item.use_case)
    try:
        path = inspect.getsourcefile(value)
        _, line = inspect.getsourcelines(value)
    except (OSError, TypeError):
        return AppMapSource(path="<runtime>")
    if path is None:
        return AppMapSource(path="<runtime>", line=line)
    try:
        relative = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        relative = path
    return AppMapSource(
        path=relative,
        line=line,
        symbol=getattr(value, "__name__", None),
    )


def _evaluation_fallback_source(
    declared: Evaluation[Any, Any],
    root: Path,
) -> AppMapSource:
    value = inspect.unwrap(declared.evaluator)
    try:
        path = inspect.getsourcefile(value)
        _, line = inspect.getsourcelines(value)
    except (OSError, TypeError):
        return AppMapSource(path="<runtime>")
    if path is None:
        return AppMapSource(path="<runtime>", line=line)
    try:
        relative = Path(path).resolve().relative_to(root).as_posix()
    except ValueError:
        relative = path
    return AppMapSource(
        path=relative,
        line=line,
        symbol=getattr(value, "__name__", None),
    )
