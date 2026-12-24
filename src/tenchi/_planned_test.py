"""Identify the generated test and verify its unshadowed use-case import."""

from __future__ import annotations

import ast
from pathlib import Path

from ._change_plans import ChangePlan
from ._openapi_operations import OperationError, project_path
from ._pytest_evidence import TestDefinitionIdentity


def planned_test_identity(
    root: Path,
    plan: ChangePlan,
) -> TestDefinitionIdentity | None:
    try:
        source_path = project_path(root, plan.test_source, label="generated test")
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
    except (OperationError, OSError, UnicodeError, SyntaxError):
        return None

    _, separator, test_name = plan.test_target.rpartition("::")
    if not separator:
        return None
    functions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and node.name == test_name
    ]
    if len(functions) != 1:
        return None
    function = functions[0]

    expected_module = f"app.features.{plan.feature}.use_cases.{plan.use_case_name}"
    test_module = plan.test_source.removesuffix(".py").replace("/", ".")
    imports: list[tuple[ast.ImportFrom, str]] = []
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        imported_module = _absolute_import_from(test_module, node)
        if imported_module != expected_module:
            continue
        for alias in node.names:
            if alias.name == plan.use_case_name:
                imports.append((node, alias.asname or alias.name))
    if len(imports) != 1:
        return None
    import_node, local_name = imports[0]
    module_bindings = _scope_bindings(tree.body, local_name)
    if len(module_bindings) != 1 or module_bindings[0] is not import_node:
        return None

    function_reference = _FunctionReference(local_name)
    function_reference.record_arguments(function.args)
    for statement in function.body:
        function_reference.visit(statement)
    if function_reference.bound or not function_reference.loaded:
        return None

    first_line = min(
        [function.lineno, *(item.lineno for item in function.decorator_list)]
    )
    return TestDefinitionIdentity(source=source_path, first_line=first_line)


def _scope_bindings(statements: list[ast.stmt], name: str) -> list[ast.AST]:
    reference = _FunctionReference(name)
    for statement in statements:
        reference.visit(statement)
    return reference.bindings


class _FunctionReference(ast.NodeVisitor):
    """Resolve one name within a module or function scope without nested scopes."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.bindings: list[ast.AST] = []
        self.loaded = False

    @property
    def bound(self) -> bool:
        return bool(self.bindings)

    def record_arguments(self, arguments: ast.arguments) -> None:
        positional = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        for argument in positional:
            if argument.arg == self.name:
                self.bindings.append(argument)
        for argument in (arguments.vararg, arguments.kwarg):
            if argument is not None and argument.arg == self.name:
                self.bindings.append(argument)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id != self.name:
            return
        if isinstance(node.ctx, ast.Load):
            self.loaded = True
        else:
            self.bindings.append(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            bound_name = alias.asname or alias.name.partition(".")[0]
            if bound_name == self.name:
                self.bindings.append(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if any((alias.asname or alias.name) == self.name for alias in node.names):
            self.bindings.append(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_definition(node)

    def visit_AsyncFunctionDef(
        self,
        node: ast.AsyncFunctionDef,
    ) -> None:
        self._visit_definition(node)

    def _visit_definition(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if node.name == self.name:
            self.bindings.append(node)
        for decorator in node.decorator_list:
            self.visit(decorator)
        self._visit_argument_defaults(node.args)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if node.name == self.name:
            self.bindings.append(node)
        for expression in [*node.decorator_list, *node.bases]:
            self.visit(expression)
        for keyword in node.keywords:
            self.visit(keyword.value)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._visit_argument_defaults(node.args)

    def _visit_argument_defaults(self, arguments: ast.arguments) -> None:
        for default in arguments.defaults:
            self.visit(default)
        for default in arguments.kw_defaults:
            if default is not None:
                self.visit(default)

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.name == self.name:
            self.bindings.append(node)
        self.generic_visit(node)

    def visit_Global(self, node: ast.Global) -> None:
        if self.name in node.names:
            self.bindings.append(node)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        if self.name in node.names:
            self.bindings.append(node)

    def visit_MatchAs(self, node: ast.MatchAs) -> None:
        if node.name == self.name:
            self.bindings.append(node)
        self.generic_visit(node)

    def visit_MatchStar(self, node: ast.MatchStar) -> None:
        if node.name == self.name:
            self.bindings.append(node)

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest == self.name:
            self.bindings.append(node)
        self.generic_visit(node)


def _absolute_import_from(test_module: str, node: ast.ImportFrom) -> str | None:
    if node.level == 0:
        return node.module
    package = test_module.rpartition(".")[0]
    parts = package.split(".") if package else []
    parents = node.level - 1
    if parents > len(parts):
        return None
    base = parts[: len(parts) - parents]
    if node.module is not None:
        base.extend(node.module.split("."))
    return ".".join(base)
