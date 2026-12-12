"""Discover declarations and relationships from application source files."""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

from ._app_map_models import (
    AppMapEdge,
    AppMapEdgeKind,
    AppMapNode,
    AppMapSource,
    ContractRecord,
    EvaluationRecord,
    GraphBuilder,
    JobRecord,
    ModuleInfo,
    RouteBinding,
    TaskRecord,
    ToolRecord,
    feature_id,
    node_details,
    symbol_id,
)
from ._app_map_syntax import (
    annotation_names,
    assigned_call,
    called_adapters,
    called_functions,
    expression_reference,
    feature_for_path,
    has_main_guard,
    imported_symbols,
    is_async_generator,
    is_test_path,
    keyword_value,
    literal_expression,
    literal_keyword,
    literal_number_keyword,
    literal_string_tuple,
    module_name,
    terminal_name,
    test_import_references,
    used_import_references,
)
from .doctor import (
    _application_python_files,  # pyright: ignore[reportPrivateUsage]
)


def read_modules(root: Path, builder: GraphBuilder) -> tuple[ModuleInfo, ...]:
    app_files = _application_python_files(root)
    root_tests = sorted((root / "tests").rglob("test_*.py"))
    modules: list[ModuleInfo] = []
    for path in dict.fromkeys((*app_files, *root_tests)):
        relative_path = path.relative_to(root)
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            builder.add_unresolved(
                "TENCHI_MAP_SOURCE_READ_ERROR",
                f"could not read source: {exc}",
                AppMapSource(path=relative_path.as_posix()),
            )
            continue
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            builder.add_unresolved(
                "TENCHI_MAP_SOURCE_PARSE_ERROR",
                f"could not parse source: {exc.msg}",
                AppMapSource(path=relative_path.as_posix(), line=exc.lineno),
            )
            continue
        module = module_name(relative_path)
        modules.append(
            ModuleInfo(
                module=module,
                path=path,
                relative=relative_path.as_posix(),
                feature=feature_for_path(relative_path),
                tree=tree,
                imports=imported_symbols(tree, module, path.name == "__init__.py"),
            )
        )
    return tuple(modules)


def discover_features(root: Path, builder: GraphBuilder) -> None:
    features_root = root / "app" / "features"
    if not features_root.is_dir():
        return
    for path in sorted(
        item
        for item in features_root.iterdir()
        if item.is_dir()
        and not item.name.startswith((".", "_"))
        and (item / "__init__.py").is_file()
    ):
        relative = path.relative_to(root).as_posix()
        builder.add_node(
            AppMapNode(
                id=feature_id(path.name),
                kind="feature",
                name=path.name,
                source=AppMapSource(path=relative),
                status="declared",
                feature=path.name,
            )
        )


def discover_source_nodes(
    modules: Sequence[ModuleInfo],
    builder: GraphBuilder,
    contracts: dict[str, ContractRecord],
    task_records: list[TaskRecord],
    job_records: list[JobRecord],
    tool_records: list[ToolRecord],
    evaluation_records: list[EvaluationRecord],
) -> None:
    for info in modules:
        if is_test_path(info.relative):
            node = AppMapNode(
                id=f"test:{info.relative}",
                kind="test",
                name=Path(info.relative).name,
                source=AppMapSource(path=info.relative, line=1),
                status="declared",
                feature=info.feature,
            )
            builder.add_node(node, module=info.module, symbol="__module__")
            continue
        if info.relative.endswith("/contracts.py"):
            _discover_contracts(info, builder, contracts)
        if info.relative.endswith("/tasks.py"):
            _discover_tasks(info, builder, task_records)
        if info.relative.endswith("/jobs.py"):
            _discover_jobs(info, builder, job_records)
        if info.relative.endswith("/tools.py"):
            _discover_tools(info, builder, tool_records)
        if info.relative.endswith("/evaluations.py"):
            _discover_evaluations(info, builder, evaluation_records)
        if "/use_cases/" in info.relative:
            _discover_functions(info, builder, kind="use-case")
        if info.relative.endswith("/policy.py"):
            _discover_functions(info, builder, kind="policy")
        _discover_ports(info, builder)
        if info.relative == "app/server/context.py":
            _discover_contexts(info, builder)
        if info.relative == "app/server/asgi.py" or has_main_guard(info.tree):
            builder.add_node(
                AppMapNode(
                    id=f"entrypoint:{info.module}",
                    kind="entrypoint",
                    name=info.module,
                    source=AppMapSource(path=info.relative, line=1),
                    status="declared",
                ),
                module=info.module,
                symbol="__module__",
            )


def _discover_contracts(
    info: ModuleInfo,
    builder: GraphBuilder,
    contracts: dict[str, ContractRecord],
) -> None:
    for statement in info.tree.body:
        symbol, call = assigned_call(statement)
        if symbol is None or call is None or terminal_name(call.func) != "contract":
            continue
        method = literal_keyword(call, "method", str)
        path = literal_keyword(call, "path", str)
        explicit_name = literal_keyword(call, "name", str)
        contract_name = explicit_name or (
            f"{method} {path}" if method is not None and path is not None else None
        )
        node_id = symbol_id("contract", info.feature, info.module, symbol)
        status_value = keyword_value(call, "status")
        responses_value = keyword_value(call, "responses")
        status = literal_keyword(call, "status", int)
        public_value = keyword_value(call, "public")
        public = literal_keyword(call, "public", bool)
        webhook_value = keyword_value(call, "webhook")
        webhook = literal_keyword(call, "webhook", bool)
        idempotency_key_value = keyword_value(call, "idempotency_key")
        idempotency_key = literal_keyword(call, "idempotency_key", bool)
        tags_value = keyword_value(call, "tags")
        tags = literal_string_tuple(call, "tags")
        details = node_details(
            export_name=symbol,
            method=method,
            path=path,
            statuses=(
                None
                if responses_value is not None
                else (status,)
                if status is not None
                else (200,)
                if status_value is None
                else None
            ),
            public=False if public_value is None else public,
            webhook=False if webhook_value is None else webhook,
            idempotency_key=(
                False if idempotency_key_value is None else idempotency_key
            ),
            tags=() if tags_value is None else tags,
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="contract",
                name=contract_name or symbol,
                source=AppMapSource(
                    path=info.relative, line=statement.lineno, symbol=symbol
                ),
                status="declared",
                feature=info.feature,
                details=details,
            ),
            module=info.module,
            symbol=symbol,
        )
        contracts[node_id] = ContractRecord(
            node_id=node_id,
            module=info.module,
            symbol=symbol,
            method=method,
            path=path,
            contract_name=contract_name,
        )


def _discover_tasks(
    info: ModuleInfo,
    builder: GraphBuilder,
    records: list[TaskRecord],
) -> None:
    for statement in info.tree.body:
        symbol, call = assigned_call(statement)
        if symbol is None or call is None or terminal_name(call.func) != "task":
            continue
        name = literal_expression(call.args[0], str) if len(call.args) >= 1 else None
        use_case = (
            expression_reference(call.args[1], info) if len(call.args) >= 2 else None
        )
        description = literal_keyword(call, "description", str)
        node_id = (
            f"task:{name}"
            if name is not None
            else symbol_id("task", info.feature, info.module, symbol)
        )
        source = AppMapSource(
            path=info.relative,
            line=statement.lineno,
            symbol=symbol,
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="task",
                name=name or symbol,
                source=source,
                status="declared",
                feature=info.feature,
                details=node_details(
                    export_name=symbol,
                    description=description,
                ),
            ),
            module=info.module,
            symbol=symbol,
        )
        records.append(
            TaskRecord(
                node_id=node_id,
                module=info.module,
                symbol=symbol,
                name=name,
                use_case=use_case,
                source=source,
            )
        )


def _discover_jobs(
    info: ModuleInfo,
    builder: GraphBuilder,
    records: list[JobRecord],
) -> None:
    for statement in info.tree.body:
        symbol, call = assigned_call(statement)
        if symbol is None or call is None or terminal_name(call.func) != "job":
            continue
        name = literal_expression(call.args[0], str) if call.args else None
        description = literal_keyword(call, "description", str)
        node_id = (
            f"job:{name}"
            if name is not None
            else symbol_id("job", info.feature, info.module, symbol)
        )
        source = AppMapSource(
            path=info.relative,
            line=statement.lineno,
            symbol=symbol,
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="job",
                name=name or symbol,
                source=source,
                status="declared",
                feature=info.feature,
                details=node_details(
                    export_name=symbol,
                    description=description,
                ),
            ),
            module=info.module,
            symbol=symbol,
        )
        records.append(
            JobRecord(
                node_id=node_id,
                module=info.module,
                symbol=symbol,
                name=name,
                source=source,
            )
        )


def _discover_tools(
    info: ModuleInfo,
    builder: GraphBuilder,
    records: list[ToolRecord],
) -> None:
    for statement in info.tree.body:
        symbol, call = assigned_call(statement)
        if symbol is None or call is None or terminal_name(call.func) != "tool":
            continue
        name = literal_expression(call.args[0], str) if call.args else None
        description = literal_keyword(call, "description", str)
        node_id = (
            f"tool:{name}"
            if name is not None
            else symbol_id("tool", info.feature, info.module, symbol)
        )
        source = AppMapSource(
            path=info.relative,
            line=statement.lineno,
            symbol=symbol,
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="tool",
                name=name or symbol,
                source=source,
                status="declared",
                feature=info.feature,
                details=node_details(
                    export_name=symbol,
                    description=description,
                    read_only=literal_keyword(call, "read_only", bool),
                    destructive=literal_keyword(call, "destructive", bool),
                    idempotent=literal_keyword(call, "idempotent", bool),
                    open_world=literal_keyword(call, "open_world", bool),
                ),
            ),
            module=info.module,
            symbol=symbol,
        )
        records.append(
            ToolRecord(
                node_id=node_id,
                module=info.module,
                symbol=symbol,
                name=name,
                source=source,
            )
        )


def _discover_evaluations(
    info: ModuleInfo,
    builder: GraphBuilder,
    records: list[EvaluationRecord],
) -> None:
    for statement in info.tree.body:
        symbol, call = assigned_call(statement)
        if symbol is None or call is None or terminal_name(call.func) != "evaluation":
            continue
        name = literal_expression(call.args[0], str) if call.args else None
        description = literal_keyword(call, "description", str)
        node_id = (
            f"evaluation:{name}"
            if name is not None
            else symbol_id("evaluation", info.feature, info.module, symbol)
        )
        source = AppMapSource(
            path=info.relative,
            line=statement.lineno,
            symbol=symbol,
        )
        builder.add_node(
            AppMapNode(
                id=node_id,
                kind="evaluation",
                name=name or symbol,
                source=source,
                status="declared",
                feature=info.feature,
                details=node_details(
                    export_name=symbol,
                    description=description,
                    kind=literal_keyword(call, "kind", str),
                    timeout=literal_number_keyword(call, "timeout"),
                    max_tokens=literal_keyword(call, "max_tokens", int),
                    max_cost_usd=literal_number_keyword(call, "max_cost_usd"),
                ),
            ),
            module=info.module,
            symbol=symbol,
        )
        records.append(
            EvaluationRecord(
                node_id=node_id,
                module=info.module,
                symbol=symbol,
                name=name,
                source=source,
            )
        )


def _discover_functions(
    info: ModuleInfo,
    builder: GraphBuilder,
    *,
    kind: Literal["use-case", "policy"],
) -> None:
    for statement in info.tree.body:
        if not isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if kind == "use-case":
            if not isinstance(statement, ast.AsyncFunctionDef):
                continue
            if is_async_generator(statement):
                continue
        if statement.name.startswith("_"):
            continue
        builder.add_node(
            AppMapNode(
                id=symbol_id(kind, info.feature, info.module, statement.name),
                kind=kind,
                name=statement.name,
                source=AppMapSource(
                    path=info.relative, line=statement.lineno, symbol=statement.name
                ),
                status="declared",
                feature=info.feature,
            ),
            module=info.module,
            symbol=statement.name,
        )


def _discover_ports(info: ModuleInfo, builder: GraphBuilder) -> None:
    for statement in info.tree.body:
        if not isinstance(statement, ast.ClassDef) or statement.name.startswith("_"):
            continue
        if not any(terminal_name(base) == "Protocol" for base in statement.bases):
            continue
        builder.add_node(
            AppMapNode(
                id=symbol_id("port", info.feature, info.module, statement.name),
                kind="port",
                name=statement.name,
                source=AppMapSource(
                    path=info.relative, line=statement.lineno, symbol=statement.name
                ),
                status="declared",
                feature=info.feature,
            ),
            module=info.module,
            symbol=statement.name,
        )


def _discover_contexts(info: ModuleInfo, builder: GraphBuilder) -> None:
    for statement in info.tree.body:
        if not isinstance(statement, ast.ClassDef) or statement.name.startswith("_"):
            continue
        builder.add_node(
            AppMapNode(
                id=f"context:{statement.name}",
                kind="context",
                name=statement.name,
                source=AppMapSource(
                    path=info.relative, line=statement.lineno, symbol=statement.name
                ),
                status="declared",
            ),
            module=info.module,
            symbol=statement.name,
        )


def discover_adapters(modules: Sequence[ModuleInfo], builder: GraphBuilder) -> None:
    ports = [node for node in builder.nodes.values() if node.kind == "port"]
    for info in modules:
        if not info.relative.startswith("app/infra/") or is_test_path(info.relative):
            continue
        for statement in info.tree.body:
            if not isinstance(statement, ast.ClassDef) or statement.name.startswith(
                "_"
            ):
                continue
            candidates = [port for port in ports if statement.name.endswith(port.name)]
            if not candidates:
                continue
            node_id = symbol_id("adapter", None, info.module, statement.name)
            builder.add_node(
                AppMapNode(
                    id=node_id,
                    kind="adapter",
                    name=statement.name,
                    source=AppMapSource(
                        path=info.relative,
                        line=statement.lineno,
                        symbol=statement.name,
                    ),
                    status="declared",
                ),
                module=info.module,
                symbol=statement.name,
            )
            if len(candidates) == 1:
                builder.add_edge(
                    AppMapEdge(
                        kind="implements",
                        source=node_id,
                        target=candidates[0].id,
                        evidence=AppMapSource(
                            path=info.relative,
                            line=statement.lineno,
                            symbol=statement.name,
                        ),
                        confidence="inferred",
                    )
                )
            else:
                builder.add_unresolved(
                    "TENCHI_MAP_AMBIGUOUS_PORT_IMPLEMENTATION",
                    f"{statement.name} matches multiple ports named "
                    f"{candidates[0].name}",
                    AppMapSource(
                        path=info.relative,
                        line=statement.lineno,
                        symbol=statement.name,
                    ),
                )


def register_wired_adapters(
    modules: Sequence[ModuleInfo], builder: GraphBuilder
) -> None:
    """Mark only adapters reached by executable entrypoint wiring."""
    functions = {
        (info.module, statement.name): (info, statement)
        for info in modules
        for statement in info.tree.body
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    adapters = {
        (module, symbol): node_id
        for (module, symbol), node_id in builder.symbol_nodes.items()
        if builder.nodes[node_id].kind == "adapter"
    }
    entrypoints = {
        node.source.path: node
        for node in builder.nodes.values()
        if node.kind == "entrypoint"
    }

    for relative, entrypoint in entrypoints.items():
        info = next((item for item in modules if item.relative == relative), None)
        if info is None:
            continue
        pending = list(called_functions(info, info.tree, functions))
        visited: set[tuple[str, str]] = set()
        reached: dict[str, AppMapSource] = called_adapters(info, info.tree, adapters)
        while pending:
            key = pending.pop()
            if key in visited:
                continue
            visited.add(key)
            definition = functions.get(key)
            if definition is None:
                continue
            function_info, function = definition
            reached.update(called_adapters(function_info, function, adapters))
            pending.extend(
                referenced
                for referenced in called_functions(
                    function_info,
                    function,
                    functions,
                )
                if referenced not in visited
            )

        for adapter_id, evidence in sorted(reached.items()):
            builder.register(adapter_id)
            builder.add_edge(
                AppMapEdge(
                    kind="depends-on",
                    source=entrypoint.id,
                    target=adapter_id,
                    evidence=evidence,
                    confidence="exact",
                )
            )


def add_ownership_edges(builder: GraphBuilder) -> None:
    for node in tuple(builder.nodes.values()):
        if node.feature is None or node.kind == "feature":
            continue
        owner_id = feature_id(node.feature)
        if owner_id not in builder.nodes:
            continue
        builder.add_edge(
            AppMapEdge(
                kind="contains-test" if node.kind == "test" else "owns",
                source=owner_id,
                target=node.id,
                evidence=node.source,
                confidence="exact",
            )
        )


def add_import_edges(modules: Sequence[ModuleInfo], builder: GraphBuilder) -> None:
    nodes_by_path: dict[str, list[AppMapNode]] = defaultdict(list)
    for node in builder.nodes.values():
        nodes_by_path[node.source.path].append(node)
    for info in modules:
        origins = nodes_by_path.get(info.relative, [])
        if not origins:
            continue
        for origin in origins:
            scope = _definition_scope(info.tree, origin)
            if scope is None:
                continue
            references = (
                test_import_references(info)
                if origin.kind == "test"
                else used_import_references(info, scope)
            )
            for reference, line in references:
                if reference.symbol is None:
                    continue
                target_id = builder.symbol_nodes.get(
                    (reference.module, reference.symbol)
                )
                if target_id is None:
                    continue
                target = builder.nodes[target_id]
                if origin.id == target_id or origin.kind in ("feature", "route"):
                    continue
                if origin.kind == "context" and target.kind == "port":
                    continue
                kind: AppMapEdgeKind = (
                    "authorizes"
                    if origin.kind == "use-case" and target.kind == "policy"
                    else "depends-on"
                )
                builder.add_edge(
                    AppMapEdge(
                        kind=kind,
                        source=origin.id,
                        target=target_id,
                        evidence=AppMapSource(
                            path=info.relative,
                            line=line,
                        ),
                        confidence="exact",
                    )
                )
                if origin.kind == "entrypoint" and target.kind == "use-case":
                    builder.register(target_id)


def _definition_scope(tree: ast.Module, node: AppMapNode) -> ast.AST | None:
    if node.kind in ("entrypoint", "test"):
        return tree
    for statement in tree.body:
        if getattr(statement, "lineno", None) != node.source.line:
            continue
        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and statement.name == node.source.symbol
        ):
            return statement
        symbol, _ = assigned_call(statement)
        if symbol == node.source.symbol:
            if node.kind == "evaluation":
                evaluator_scope = _evaluation_scope(tree, statement)
                if evaluator_scope is not None:
                    return evaluator_scope
            return statement
    return None


def _evaluation_scope(
    tree: ast.Module,
    statement: ast.stmt,
) -> ast.AsyncFunctionDef | None:
    _, call = assigned_call(statement)
    if call is None:
        return None
    value = keyword_value(call, "evaluator")
    if not isinstance(value, ast.Name):
        return None
    return next(
        (
            candidate
            for candidate in tree.body
            if isinstance(candidate, ast.AsyncFunctionDef)
            and candidate.name == value.id
        ),
        None,
    )


def add_context_port_edges(
    modules: Sequence[ModuleInfo], builder: GraphBuilder
) -> dict[str, str]:
    fields: dict[str, str] = {}
    info = next(
        (item for item in modules if item.relative == "app/server/context.py"), None
    )
    if info is None:
        return fields
    for statement in info.tree.body:
        if not isinstance(statement, ast.ClassDef):
            continue
        context_id = builder.symbol_nodes.get((info.module, statement.name))
        if context_id is None:
            continue
        for member in statement.body:
            if not isinstance(member, ast.AnnAssign) or not isinstance(
                member.target, ast.Name
            ):
                continue
            for name in annotation_names(member.annotation):
                reference = info.imports.get(name)
                if reference is None or reference.symbol is None:
                    continue
                port_id = builder.symbol_nodes.get((reference.module, reference.symbol))
                if port_id is None or builder.nodes[port_id].kind != "port":
                    continue
                existing = fields.get(member.target.id)
                if existing is not None and existing != port_id:
                    builder.add_unresolved(
                        "TENCHI_MAP_AMBIGUOUS_CONTEXT_PORT",
                        (
                            f"context field {member.target.id!r} resolves to "
                            "multiple ports"
                        ),
                        AppMapSource(path=info.relative, line=member.lineno),
                    )
                    continue
                fields[member.target.id] = port_id
                builder.add_edge(
                    AppMapEdge(
                        kind="depends-on",
                        source=context_id,
                        target=port_id,
                        evidence=AppMapSource(path=info.relative, line=member.lineno),
                        confidence="exact",
                    )
                )
    return fields


def add_use_case_port_edges(
    modules: Sequence[ModuleInfo],
    builder: GraphBuilder,
    context_fields: Mapping[str, str],
) -> None:
    if not context_fields:
        return
    for info in modules:
        if "/use_cases/" not in info.relative:
            continue
        function_nodes = {
            node.source.symbol: node
            for node in builder.nodes.values()
            if node.kind == "use-case" and node.source.path == info.relative
        }
        for statement in info.tree.body:
            if not isinstance(statement, ast.AsyncFunctionDef):
                continue
            origin = function_nodes.get(statement.name)
            if origin is None:
                continue
            for node in ast.walk(statement):
                if not (
                    isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name)
                    and node.value.id == "context"
                ):
                    continue
                port_id = context_fields.get(node.attr)
                if port_id is None:
                    continue
                builder.add_edge(
                    AppMapEdge(
                        kind="depends-on",
                        source=origin.id,
                        target=port_id,
                        evidence=AppMapSource(path=info.relative, line=node.lineno),
                        confidence="exact",
                    )
                )


def route_bindings(modules: Sequence[ModuleInfo]) -> tuple[RouteBinding, ...]:
    bindings: list[RouteBinding] = []
    for info in modules:
        if not info.relative.endswith("/routes.py"):
            continue
        for node in ast.walk(info.tree):
            if not (
                isinstance(node, ast.Call)
                and terminal_name(node.func) == "route"
                and len(node.args) >= 2
            ):
                continue
            bindings.append(
                RouteBinding(
                    contract=expression_reference(node.args[0], info),
                    use_case=expression_reference(node.args[1], info),
                    source=AppMapSource(path=info.relative, line=node.lineno),
                )
            )
    return tuple(bindings)
