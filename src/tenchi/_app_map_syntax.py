"""Source-level name resolution and scope traversal for the application map."""

from __future__ import annotations

import ast
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import cast

from ._app_map_models import AppMapSource, ImportBinding, ModuleInfo, SymbolRef


def module_name(relative: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def feature_for_path(relative: Path) -> str | None:
    parts = relative.parts
    if len(parts) >= 3 and parts[:2] == ("app", "features"):
        return parts[2]
    return None


def is_test_path(relative: str) -> bool:
    path = Path(relative)
    return path.name.startswith("test_")


def has_main_guard(tree: ast.Module) -> bool:
    for statement in tree.body:
        if not isinstance(statement, ast.If) or not isinstance(
            statement.test, ast.Compare
        ):
            continue
        comparison = statement.test
        if len(comparison.ops) != 1 or not isinstance(comparison.ops[0], ast.Eq):
            continue
        values = (comparison.left, *comparison.comparators)
        has_name = any(
            isinstance(value, ast.Name) and value.id == "__name__" for value in values
        )
        has_main = any(
            isinstance(value, ast.Constant) and value.value == "__main__"
            for value in values
        )
        if has_name and has_main:
            return True
    return False


def assigned_call(statement: ast.stmt) -> tuple[str | None, ast.Call | None]:
    target: ast.expr | None = None
    value: ast.expr | None = None
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        target = statement.targets[0]
        value = statement.value
    elif isinstance(statement, ast.AnnAssign):
        target = statement.target
        value = statement.value
    if isinstance(target, ast.Name) and isinstance(value, ast.Call):
        return target.id, value
    return None, None


def literal_expression[ValueT: (str, int, bool)](
    value: ast.expr,
    expected: type[ValueT],
) -> ValueT | None:
    try:
        literal = ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return literal if type(literal) is expected else None


def literal_keyword[ValueT: (str, int, bool)](
    call: ast.Call, name: str, expected: type[ValueT]
) -> ValueT | None:
    value = next((item.value for item in call.keywords if item.arg == name), None)
    if value is None:
        return None
    return literal_expression(value, expected)


def literal_number_keyword(call: ast.Call, name: str) -> float | int | None:
    value = keyword_value(call, name)
    if value is None:
        return None
    try:
        literal = ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    return literal if type(literal) in (float, int) else None


def keyword_value(call: ast.Call, name: str) -> ast.expr | None:
    return next((item.value for item in call.keywords if item.arg == name), None)


def literal_string_tuple(call: ast.Call, name: str) -> tuple[str, ...] | None:
    value = next((item.value for item in call.keywords if item.arg == name), None)
    if value is None:
        return None
    try:
        literal = ast.literal_eval(value)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    if isinstance(literal, (tuple, list)):
        items = cast(Sequence[object], literal)
        if all(isinstance(item, str) for item in items):
            return tuple(cast(str, item) for item in items)
    return None


def terminal_name(value: ast.expr) -> str | None:
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute):
        return value.attr
    if isinstance(value, ast.Subscript):
        return terminal_name(value.value)
    return None


class _YieldVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.found = False

    def visit_Yield(self, node: ast.Yield) -> None:
        self.found = True

    def visit_YieldFrom(self, node: ast.YieldFrom) -> None:
        self.found = True

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return


def is_async_generator(function: ast.AsyncFunctionDef) -> bool:
    visitor = _YieldVisitor()
    for statement in function.body:
        visitor.visit(statement)
    return visitor.found


class _ScopeVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.nodes: list[ast.AST] = []

    def generic_visit(self, node: ast.AST) -> None:
        self.nodes.append(node)
        super().generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return


def _scope_nodes(
    scope: ast.AST, *, include_signature: bool = False
) -> tuple[ast.AST, ...]:
    """Return nodes executed by one module or function, excluding nested scopes."""
    visitor = _ScopeVisitor()
    if include_signature and isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        visitor.visit(scope.args)
        if scope.returns is not None:
            visitor.visit(scope.returns)
        for decorator in scope.decorator_list:
            visitor.visit(decorator)
    body = getattr(scope, "body", ())
    if isinstance(body, list):
        for statement in cast(list[ast.stmt], body):
            visitor.visit(statement)
    return tuple(visitor.nodes)


class _ImportVisitor(ast.NodeVisitor):
    def __init__(self, module: str, is_package: bool) -> None:
        self.bindings: dict[str, ImportBinding] = {}
        self._package = module.split(".") if is_package else module.split(".")[:-1]

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname is None:
                local_name = alias.name.split(".")[0]
                target_module = local_name
            else:
                local_name = alias.asname
                target_module = alias.name
            self.bindings[local_name] = ImportBinding(
                reference=SymbolRef(module=target_module, symbol=None),
                line=node.lineno,
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            keep = max(0, len(self._package) - (node.level - 1))
            base = self._package[:keep]
        else:
            base = []
        if node.module:
            base.extend(node.module.split("."))
        target_module = ".".join(base)
        for alias in node.names:
            if alias.name == "*":
                continue
            self.bindings[alias.asname or alias.name] = ImportBinding(
                reference=SymbolRef(module=target_module, symbol=alias.name),
                line=node.lineno,
            )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        return

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        return


def _collect_imports(
    scope: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef,
    module: str,
    is_package: bool,
) -> dict[str, ImportBinding]:
    visitor = _ImportVisitor(module, is_package)
    for statement in scope.body:
        visitor.visit(statement)
    return visitor.bindings


def imported_symbols(
    tree: ast.Module, module: str, is_package: bool
) -> dict[str, SymbolRef]:
    return {
        name: binding.reference
        for name, binding in _collect_imports(tree, module, is_package).items()
    }


def _imports_for_scope(info: ModuleInfo, scope: ast.AST) -> dict[str, ImportBinding]:
    bindings = _collect_imports(
        info.tree,
        info.module,
        info.path.name == "__init__.py",
    )
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        bindings.update(
            _collect_imports(
                scope,
                info.module,
                info.path.name == "__init__.py",
            )
        )
    return bindings


def _attribute_chain(value: ast.expr) -> tuple[str, ...] | None:
    parts: list[str] = []
    current = value
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    parts.append(current.id)
    return tuple(reversed(parts))


def _reference_from_expression(
    value: ast.expr,
    *,
    module: str,
    imports: Mapping[str, ImportBinding],
) -> SymbolRef | None:
    chain = _attribute_chain(value)
    if chain is None:
        return None
    binding = imports.get(chain[0])
    if len(chain) == 1:
        return (
            binding.reference
            if binding is not None
            else SymbolRef(module=module, symbol=chain[0])
        )
    if binding is None:
        return None
    target_parts = [binding.reference.module]
    if binding.reference.symbol is not None:
        target_parts.append(binding.reference.symbol)
    target_parts.extend(chain[1:-1])
    return SymbolRef(module=".".join(target_parts), symbol=chain[-1])


def expression_reference(value: ast.expr, info: ModuleInfo) -> SymbolRef | None:
    imports = {
        name: ImportBinding(reference=reference, line=0)
        for name, reference in info.imports.items()
    }
    return _reference_from_expression(value, module=info.module, imports=imports)


def used_import_references(
    info: ModuleInfo,
    scope: ast.AST,
) -> tuple[tuple[SymbolRef, int], ...]:
    imports = _imports_for_scope(info, scope)
    references: dict[tuple[str, str | None], int] = {}
    for node in _scope_nodes(scope, include_signature=True):
        if not isinstance(node, (ast.Name, ast.Attribute)) or not isinstance(
            getattr(node, "ctx", None), ast.Load
        ):
            continue
        chain = _attribute_chain(node)
        if chain is None or chain[0] not in imports:
            continue
        reference = _reference_from_expression(
            node,
            module=info.module,
            imports=imports,
        )
        if reference is None:
            continue
        key = (reference.module, reference.symbol)
        references[key] = min(references.get(key, sys.maxsize), imports[chain[0]].line)
    return tuple(
        (SymbolRef(module=module, symbol=symbol), line)
        for (module, symbol), line in sorted(
            references.items(),
            key=lambda item: (item[0][0], item[0][1] or "", item[1]),
        )
    )


def test_import_references(info: ModuleInfo) -> tuple[tuple[SymbolRef, int], ...]:
    """Attribute imports used by top-level pytest test functions to the file."""
    scopes = [
        statement
        for statement in info.tree.body
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
        and statement.name.startswith("test_")
    ]
    references: dict[tuple[str, str | None], int] = {}
    for scope in scopes:
        for reference, line in used_import_references(info, scope):
            key = (reference.module, reference.symbol)
            references[key] = min(references.get(key, sys.maxsize), line)
    return tuple(
        (SymbolRef(module=module, symbol=symbol), line)
        for (module, symbol), line in sorted(
            references.items(),
            key=lambda item: (item[0][0], item[0][1] or "", item[1]),
        )
    )


def called_functions(
    info: ModuleInfo,
    scope: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef,
    functions: Mapping[
        tuple[str, str],
        tuple[ModuleInfo, ast.FunctionDef | ast.AsyncFunctionDef],
    ],
) -> tuple[tuple[str, str], ...]:
    imports = _imports_for_scope(info, scope)
    references: set[tuple[str, str]] = set()
    for node in _scope_nodes(scope):
        if not isinstance(node, ast.Call):
            continue
        expressions = (
            node.func,
            *node.args,
            *(keyword.value for keyword in node.keywords),
        )
        for expression in expressions:
            for candidate in ast.walk(expression):
                if not isinstance(candidate, (ast.Name, ast.Attribute)):
                    continue
                reference = _reference_from_expression(
                    candidate,
                    module=info.module,
                    imports=imports,
                )
                if reference is None or reference.symbol is None:
                    continue
                key = (reference.module, reference.symbol)
                if key in functions:
                    references.add(key)
    return tuple(sorted(references))


def called_adapters(
    info: ModuleInfo,
    scope: ast.Module | ast.FunctionDef | ast.AsyncFunctionDef,
    adapters: Mapping[tuple[str, str], str],
) -> dict[str, AppMapSource]:
    imports = _imports_for_scope(info, scope)
    reached: dict[str, AppMapSource] = {}
    for node in _scope_nodes(scope):
        if not isinstance(node, ast.Call):
            continue
        reference = _reference_from_expression(
            node.func,
            module=info.module,
            imports=imports,
        )
        if reference is None or reference.symbol is None:
            continue
        adapter_id = adapters.get((reference.module, reference.symbol))
        if adapter_id is None:
            continue
        evidence = AppMapSource(path=info.relative, line=node.lineno)
        existing = reached.get(adapter_id)
        if existing is None or (evidence.line or 0) < (existing.line or 0):
            reached[adapter_id] = evidence
    return reached


def annotation_names(annotation: ast.expr) -> set[str]:
    return {node.id for node in ast.walk(annotation) if isinstance(node, ast.Name)}
