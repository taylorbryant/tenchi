"""Architecture checks for ``tenchi doctor``.

Doctor enforces the dependency direction that keeps Tenchi apps honest:

- Domain and schema code must not import infrastructure or the HTTP runtime.
- Use cases may import schemas, ports, policies, the app context, and
  shared errors — never concrete infrastructure or server composition.
- Policies take their subjects as arguments: they import schemas, domain
  types, and shared errors, and nothing with I/O behind it.
- Routes bind contracts to use cases but must not import infrastructure.
- Tasks bind operational names to use cases but must not import infrastructure.
- Tools bind machine-facing contracts to use cases but must not import
  infrastructure.
- Evaluations bind typed cases to evaluators but must not import infrastructure
  or server composition.
- Jobs declare producer messages; handlers are bound at the composition root.
- Shared code must not depend on features.
- Infrastructure implements ports; it must not import use cases, routes,
  contracts, or server composition.
- Server composition is the root: it may import anything.

Checks are static: modules under ``app/`` are parsed with ``ast``, imports
are resolved (including relative imports), classified by the prescribed
structure, and validated against the rules above. Test modules are exempt.
Absence of optional structure is fine; only misplacement and forbidden
dependencies are findings.
"""

from __future__ import annotations

import ast
import io
import os
import tokenize
from dataclasses import dataclass
from pathlib import Path

from ._generation import GENERATED_INCOMPLETE_PRAGMA

Category = str

# Composition modules every application needs. The modules that compose
# jobs, tasks, tools, evaluations, and preflight checks are optional; the
# CLI treats an absent default target as "not configured".
_STRUCTURE = (
    "app/__init__.py",
    "app/features/__init__.py",
    "app/server/__init__.py",
    "app/server/asgi.py",
    "app/server/context.py",
    "app/server/routes.py",
)

_FEATURE_KINDS: dict[str, Category] = {
    "schemas": "schemas",
    "domain": "schemas",
    "ports": "ports",
    "contracts": "contracts",
    "routes": "routes",
    "tasks": "tasks",
    "tools": "tools",
    "evaluations": "evaluations",
    "jobs": "jobs",
    "use_cases": "use_cases",
    "policy": "policy",
    "tests": "tests",
}

_HTTP_RULES: dict[Category, str] = {
    "http_runtime": "must not import the HTTP runtime",
    "tenchi_runtime": "must not import the Tenchi server or client runtime",
}

# Names re-exported from the tenchi package root that belong to the
# runtime; importing them from the root is the same dependency.
_RUNTIME_REEXPORTS = frozenset(
    {"create_app", "execute", "Client", "UnexpectedResponseError", "RequestInfo"}
)
_TASK_REEXPORTS = frozenset(
    {
        "create_task_runner",
        "task",
        "task_group",
        "Task",
        "TaskBindingError",
        "TaskGroup",
        "TaskInputError",
        "TaskNotFoundError",
        "TaskResultError",
        "TaskRunner",
    }
)
_JOB_REEXPORTS = frozenset(
    {
        "create_job_dispatcher",
        "job",
        "job_group",
        "job_handler",
        "job_message",
        "Job",
        "JobBindingError",
        "JobDispatcher",
        "JobGroup",
        "JobHandler",
        "JobMessage",
        "JobNotFoundError",
        "JobPayloadError",
        "JobResultError",
    }
)
_TOOL_REEXPORTS = frozenset(
    {
        "create_tool_runner",
        "tool",
        "tool_group",
        "tool_handler",
        "tool_manifest",
        "Tool",
        "ToolBinding",
        "ToolBindingError",
        "ToolGroup",
        "ToolInputError",
        "ToolInvocationError",
        "ToolNotFoundError",
        "ToolResultError",
        "ToolRunner",
    }
)
_EVALUATION_REEXPORTS = frozenset(
    {
        "create_evaluation_runner",
        "evaluation",
        "evaluation_case",
        "evaluation_group",
        "evaluation_metric",
        "evaluation_result",
        "Evaluation",
        "EvaluationBindingError",
        "EvaluationBudgetOutcome",
        "EvaluationBudgetStatus",
        "EvaluationCase",
        "EvaluationCaseOutcome",
        "EvaluationCaseStatus",
        "EvaluationGroup",
        "EvaluationKind",
        "EvaluationMeasurement",
        "EvaluationMetric",
        "EvaluationMetricOutcome",
        "EvaluationNotFoundError",
        "EvaluationOutcome",
        "EvaluationReport",
        "EvaluationResultError",
        "EvaluationRunner",
        "MAX_EVALUATION_TOKENS",
    }
)

# Forbidden import targets per source category, with the rule each enforces.
_RULES: dict[Category, dict[Category, str]] = {
    "schemas": {
        "infra": "domain and schema code must not import infrastructure",
        "server": "domain and schema code must not import server composition",
        "context": "domain and schema code must not import the app context",
        "tasks": "domain and schema code must not import task declarations",
        "tools": "domain and schema code must not import tool declarations",
        "evaluations": "domain and schema code must not import evaluations",
        "jobs": "domain and schema code must not import job declarations",
        **{k: f"domain and schema code {v}" for k, v in _HTTP_RULES.items()},
    },
    "ports": {
        "infra": "ports describe needs; they must not import infrastructure",
        "server": "ports must not import server composition",
        "context": "ports must not import the app context",
        "tasks": "ports must not import task declarations",
        "tools": "ports must not import tool declarations",
        "evaluations": "ports must not import evaluations",
        "jobs": "ports must not import job declarations",
        **{k: f"ports {v}" for k, v in _HTTP_RULES.items()},
    },
    "contracts": {
        "infra": "contracts must not import infrastructure",
        "server": "contracts must not import server composition",
        "context": "contracts must not import the app context",
        "use_cases": "contracts must not import use cases",
        "tasks": "contracts must not import tasks",
        "tools": "contracts must not import tools",
        "evaluations": "contracts must not import evaluations",
        "jobs": "contracts must not import jobs",
        **{k: f"contracts {v}" for k, v in _HTTP_RULES.items()},
    },
    "policy": {
        "infra": "policies must not import infrastructure",
        "server": "policies must not import server composition",
        "context": "policies must not import the app context; they take "
        "their subjects as arguments",
        "use_cases": "policies must not import use cases",
        "routes": "policies must not import routes",
        "contracts": "policies must not import contracts",
        "tasks": "policies must not import tasks",
        "tools": "policies must not import tools",
        "evaluations": "policies must not import evaluations",
        "jobs": "policies must not import jobs",
        **{k: f"policies {v}" for k, v in _HTTP_RULES.items()},
    },
    "feature": {
        "infra": "feature packages must not import infrastructure",
        "server": "feature packages must not import server composition",
        "context": "feature packages must not import the app context",
        "use_cases": "feature packages must not import use cases",
        "routes": "feature packages must not import routes",
        "tasks": "feature packages must not import task declarations",
        "tools": "feature packages must not import tool declarations",
        "evaluations": "feature packages must not import evaluations",
        "jobs": "feature packages must not import job declarations",
        **{k: f"feature packages {v}" for k, v in _HTTP_RULES.items()},
    },
    "use_cases": {
        "infra": "use cases must not import concrete infrastructure",
        "server": (
            "use cases may import the app context (app.server.context) "
            "but no other server composition module"
        ),
        "routes": "use cases must not import routes",
        "tasks": "use cases must not import task declarations",
        "tools": "use cases must not import tool declarations",
        "evaluations": "use cases must not import evaluations",
        **{k: f"use cases {v}" for k, v in _HTTP_RULES.items()},
    },
    "routes": {
        "infra": "routes must not import concrete infrastructure",
        "server": "routes must not import server composition",
        "tasks": "routes must not import task declarations",
        "tools": "routes must not import tool declarations",
        "evaluations": "routes must not import evaluations",
        "jobs": "routes must not import job declarations",
        **{k: f"routes {v}" for k, v in _HTTP_RULES.items()},
    },
    "tasks": {
        "infra": "tasks must not import concrete infrastructure",
        "server": "tasks must not import server composition",
        "context": "tasks bind use cases; they must not import the app context",
        "routes": "tasks must not import routes",
        "contracts": "tasks must not import contracts",
        "tools": "tasks must not import tool declarations",
        "evaluations": "tasks must not import evaluations",
        "jobs": "tasks must not import job declarations",
        **{k: f"tasks {v}" for k, v in _HTTP_RULES.items()},
    },
    "jobs": {
        "infra": "job declarations must not import concrete infrastructure",
        "server": "job declarations must not import server composition",
        "context": "job declarations must not import the app context",
        "use_cases": "job declarations must not import use cases",
        "routes": "job declarations must not import routes",
        "contracts": "job declarations must not import contracts",
        "tasks": "job declarations must not import tasks",
        "tools": "job declarations must not import tools",
        "evaluations": "job declarations must not import evaluations",
        **{k: f"job declarations {v}" for k, v in _HTTP_RULES.items()},
    },
    "tools": {
        "infra": "tools must not import concrete infrastructure",
        "server": "tools must not import server composition",
        "context": "tools bind use cases; they must not import the app context",
        "routes": "tools must not import routes",
        "contracts": "tools must not import HTTP contracts",
        "tasks": "tools must not import task declarations",
        "jobs": "tools must not import job declarations",
        "evaluations": "tools must not import evaluations",
        **{k: f"tools {v}" for k, v in _HTTP_RULES.items()},
    },
    "evaluations": {
        "infra": "evaluations must not import concrete infrastructure",
        "server": "evaluations must not import server composition",
        "context": "evaluations must not import the app context",
        "routes": "evaluations must not import routes",
        "contracts": "evaluations must not import HTTP contracts",
        "tasks": "evaluations must not import task declarations",
        "tools": "evaluations must not import tool declarations",
        "jobs": "evaluations must not import job declarations",
        **{k: f"evaluations {v}" for k, v in _HTTP_RULES.items()},
    },
    "shared": {
        "feature": "shared code must not depend on features",
        "infra": "shared code must not import infrastructure",
        "server": "shared code must not import server composition",
        "context": "shared code must not import the app context",
        "schemas": "shared code must not depend on features",
        "ports": "shared code must not depend on features",
        "contracts": "shared code must not depend on features",
        "routes": "shared code must not depend on features",
        "use_cases": "shared code must not depend on features",
        "policy": "shared code must not depend on features",
        "tasks": "shared code must not depend on features",
        "tools": "shared code must not depend on features",
        "evaluations": "shared code must not depend on features",
        "jobs": "shared code must not depend on features",
        **{k: f"shared code {v}" for k, v in _HTTP_RULES.items()},
    },
    "infra": {
        "server": "infrastructure must not import server composition",
        "context": "infrastructure must not import the app context",
        "use_cases": "infrastructure implements ports; it must not import use cases",
        "routes": "infrastructure must not import routes",
        "contracts": "infrastructure must not import contracts",
        "tasks": "infrastructure must not import tasks",
        "tools": "infrastructure must not import tools",
        "evaluations": "infrastructure must not import evaluations",
        "jobs": "infrastructure must not import jobs",
    },
    "server": {},
}


@dataclass(frozen=True, slots=True)
class Finding:
    """One doctor problem, anchored to a file (and line, when known)."""

    path: str
    line: int
    message: str
    code: str

    def render(self) -> str:
        location = f"{self.path}:{self.line}" if self.line else self.path
        return f"{location}  {self.message}"


def run_doctor(root: Path) -> list[Finding]:
    """Check the application at ``root`` and return all findings."""
    findings = _structure_findings(root)
    findings.extend(_symlink_findings(root))
    findings.extend(_generated_incomplete_findings(root))

    for path in _application_python_files(root):
        relative = path.relative_to(root)
        parts = _module_parts(relative)
        # These two initializers run on imports from multiple layers.
        source_category = (
            "shared"
            if parts in {("app",), ("app", "features")}
            else _classify_module(parts)
        )
        if source_category == "tests":
            continue

        findings.extend(_placement_findings(relative, parts, source_category))

        # Every non-test module is parsed, whatever its category — a file
        # doctor has no rules for can still hide a syntax error.
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError) as exc:
            findings.append(
                Finding(
                    path=relative.as_posix(),
                    line=0,
                    message=(f"could not read UTF-8 source: {type(exc).__name__}"),
                    code="TENCHI_DOCTOR_SOURCE_ERROR",
                )
            )
            continue
        except SyntaxError as exc:
            findings.append(
                Finding(
                    path=relative.as_posix(),
                    line=exc.lineno or 0,
                    message=f"could not parse: {exc.msg}",
                    code="TENCHI_DOCTOR_SYNTAX_ERROR",
                )
            )
            continue

        rules = _RULES.get(source_category) if source_category else None
        if rules:
            findings.extend(_import_findings(tree, relative, rules))

    findings.extend(_authorization_findings(root))
    return findings


def _generated_incomplete_findings(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in _application_python_files(root):
        relative = path.relative_to(root)
        try:
            source = path.read_text(encoding="utf-8")
            tokens = tokenize.generate_tokens(io.StringIO(source).readline)
            for token in tokens:
                if (
                    token.type == tokenize.COMMENT
                    and token.string.strip() == GENERATED_INCOMPLETE_PRAGMA
                ):
                    findings.append(
                        Finding(
                            path=relative.as_posix(),
                            line=token.start[0],
                            message=(
                                "generated placeholder remains; implement this "
                                "file and remove '# tenchi: incomplete'"
                            ),
                            code="TENCHI_DOCTOR_GENERATED_INCOMPLETE",
                        )
                    )
        except (OSError, UnicodeError, tokenize.TokenError, SyntaxError):
            continue  # source and syntax failures are reported by the normal pass
    return findings


def _placement_findings(
    relative: Path, parts: tuple[str, ...], category: Category | None
) -> list[Finding]:
    """Flag modules and packages that would escape dependency checks."""
    if (
        len(parts) >= 2
        and parts[0] == "app"
        and (
            parts[1] not in {"features", "shared", "infra", "server"}
            or (len(parts) == 2 and relative.name != "__init__.py")
        )
    ):
        return [
            Finding(
                path=relative.as_posix(),
                line=0,
                message=(
                    "unrecognized top-level application module: place shared "
                    "code under app/shared, infrastructure under app/infra, "
                    "features under app/features, or composition under app/server"
                ),
                code="TENCHI_DOCTOR_UNRECOGNIZED_APP_MODULE",
            )
        ]
    if parts[1:2] != ("features",) or category is not None:
        return []
    if len(parts) <= 2 or (relative.name == "__init__.py" and len(parts) == 3):
        return []
    return [
        Finding(
            path=relative.as_posix(),
            line=0,
            message=(
                "unrecognized feature module: features contain schemas.py, "
                "ports.py, contracts.py, routes.py, tasks.py, policy.py, "
                "tools.py, evaluations.py, jobs.py, use_cases/, and tests/ only"
            ),
            code="TENCHI_DOCTOR_UNRECOGNIZED_FEATURE_MODULE",
        )
    ]


_PUBLIC_PRAGMA = "# doctor: public"


def _authorization_findings(root: Path) -> list[Finding]:
    """Flag use cases that skip authorization in an app that uses it.

    This is a consistency check, not a proof: if any use case references
    authorization (``require_user``, ``require_service``, ``context.user``, or
    a policy import), every use case must do the same or carry the explicit
    ``# doctor: public`` pragma. Apps with no authorization anywhere are left
    alone.
    """
    surveyed: list[tuple[Path, bool, bool]] = []
    for path in _application_python_files(root):
        relative = path.relative_to(root)
        if relative.name == "__init__.py":
            continue
        if _classify_module(_module_parts(relative)) != "use_cases":
            continue
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue  # already reported by the parse pass
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue  # already reported by the parse pass
        guarded = _references_authorization(tree, relative)
        surveyed.append((relative, guarded, _has_public_pragma(source)))

    if not any(guarded for _, guarded, _ in surveyed):
        return []

    return [
        Finding(
            path=relative.as_posix(),
            line=0,
            message=(
                "use case makes no authorization reference while other use "
                "cases in this app do; call require_user/require_service or a "
                "policy, read context.user, or mark deliberate "
                f"exposure with {_PUBLIC_PRAGMA!r}"
            ),
            code="TENCHI_DOCTOR_AUTHORIZATION_INCONSISTENT",
        )
        for relative, guarded, has_pragma in surveyed
        if not guarded and not has_pragma
    ]


def _has_public_pragma(source: str) -> bool:
    """True when ``# doctor: public`` appears as an actual comment.

    A substring match would also fire inside docstrings and string
    literals — text that merely *mentions* the pragma must not exempt a
    use case from the authorization check.
    """
    try:
        tokens = tokenize.generate_tokens(io.StringIO(source).readline)
        return any(
            token.type == tokenize.COMMENT and "doctor: public" in token.string
            for token in tokens
        )
    except (tokenize.TokenError, SyntaxError):
        return False


def _references_authorization(tree: ast.Module, relative: Path) -> bool:
    for _, target in _imports(tree, relative):
        if _classify_module(target) == "policy":
            return True
        if target and target[-1] in {"require_service", "require_user"}:
            return True
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            if node.attr in {"require_service", "require_user"}:
                return True
            # Only context.user counts — todo.user on a domain object is
            # data access, not an authorization guard.
            if (
                node.attr == "user"
                and isinstance(node.value, ast.Name)
                and node.value.id == "context"
            ):
                return True
        if isinstance(node, ast.Name) and node.id in {
            "require_service",
            "require_user",
        }:
            return True
    return False


def _structure_findings(root: Path) -> list[Finding]:
    return [
        Finding(
            path=rel,
            line=0,
            message="missing (expected by the prescribed structure)",
            code="TENCHI_DOCTOR_MISSING_STRUCTURE",
        )
        for rel in _STRUCTURE
        if not (root / rel).is_file()
    ]


def _symlink_findings(root: Path) -> list[Finding]:
    """Reject app symlinks instead of scanning them version-dependently."""
    app = root / "app"
    findings: list[Finding] = []
    if app.is_symlink():
        return [
            Finding(
                path="app",
                line=0,
                message="symlinked application paths are unsupported",
                code="TENCHI_DOCTOR_SYMLINKED_PATH",
            )
        ]
    if not app.is_dir():
        return findings
    for current, directories, files in os.walk(app, followlinks=False):
        parent = Path(current)
        retained: list[str] = []
        for name in directories:
            path = parent / name
            if path.is_symlink():
                findings.append(
                    Finding(
                        path=path.relative_to(root).as_posix(),
                        line=0,
                        message="symlinked application paths are unsupported",
                        code="TENCHI_DOCTOR_SYMLINKED_PATH",
                    )
                )
            else:
                retained.append(name)
        directories[:] = retained
        for name in files:
            path = parent / name
            if path.is_symlink():
                findings.append(
                    Finding(
                        path=path.relative_to(root).as_posix(),
                        line=0,
                        message="symlinked application paths are unsupported",
                        code="TENCHI_DOCTOR_SYMLINKED_PATH",
                    )
                )
    return sorted(findings, key=lambda finding: finding.path)


def _application_python_files(root: Path) -> list[Path]:
    """Return real Python files below app without following any symlink."""
    app = root / "app"
    if app.is_symlink() or not app.is_dir():
        return []
    paths: list[Path] = []
    for current, directories, files in os.walk(app, followlinks=False):
        parent = Path(current)
        directories[:] = [
            name for name in directories if not (parent / name).is_symlink()
        ]
        paths.extend(
            path
            for name in files
            if name.endswith(".py") and not (path := parent / name).is_symlink()
        )
    return sorted(paths)


def _import_findings(
    tree: ast.Module, relative: Path, rules: dict[Category, str]
) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[int, str]] = set()
    for line, target in _imports(tree, relative):
        category = _classify_module(target)
        if category is None:
            continue
        reason = rules.get(category)
        if reason is None:
            continue
        dotted = ".".join(target)
        if (line, dotted) in seen:
            continue
        seen.add((line, dotted))
        findings.append(
            Finding(
                path=relative.as_posix(),
                line=line,
                message=f"imports {dotted}: {reason}",
                code="TENCHI_DOCTOR_FORBIDDEN_IMPORT",
            )
        )
    return findings


def _imports(tree: ast.Module, relative: Path) -> list[tuple[int, tuple[str, ...]]]:
    """Resolve every import in the module to absolute dotted parts."""
    parts = _module_parts(relative)
    is_package = relative.name == "__init__.py"
    containing = parts if is_package else parts[:-1]

    resolved: list[tuple[int, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                resolved.append((node.lineno, tuple(alias.name.split("."))))
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base: tuple[str, ...] = ()
            else:
                base = containing[: len(containing) - (node.level - 1)]
            module = tuple(node.module.split(".")) if node.module else ()
            # Resolve per imported name first: `from app.server import
            # context` depends on app.server.context (allowed in use
            # cases), not on server composition at large. Fall back to
            # the module path when the name itself classifies nowhere.
            for alias in node.names:
                candidate = base + module + (alias.name,)
                if _classify_module(candidate) is not None:
                    resolved.append((node.lineno, candidate))
                else:
                    resolved.append((node.lineno, base + module))
    return resolved


def _module_parts(relative: Path) -> tuple[str, ...]:
    parts = relative.with_suffix("").parts
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return parts


def _classify_module(parts: tuple[str, ...]) -> Category | None:
    if not parts:
        return None
    if parts[0] != "app":
        if parts[0] in ("starlette", "uvicorn"):
            return "http_runtime"
        if parts[0] == "tenchi" and parts[1:2] in (
            ("server",),
            ("client",),
            ("execution",),
        ):
            return "tenchi_runtime"
        if parts[0] == "tenchi" and parts[1:2] == ("tasks",):
            return "tasks"
        if parts[0] == "tenchi" and parts[1:2] == ("jobs",):
            return "jobs"
        if parts[0] == "tenchi" and parts[1:2] == ("tools",):
            return "tools"
        if parts[0] == "tenchi" and parts[1:2] == ("evaluations",):
            return "evaluations"
        # Root re-exports reach the same runtime: `from tenchi import
        # execute` must not slip past what `from tenchi.execution import
        # execute` is denied.
        if parts[0] == "tenchi" and parts[1:2] and parts[1] in _RUNTIME_REEXPORTS:
            return "tenchi_runtime"
        if parts[0] == "tenchi" and parts[1:2] and parts[1] in _TASK_REEXPORTS:
            return "tasks"
        if parts[0] == "tenchi" and parts[1:2] and parts[1] in _JOB_REEXPORTS:
            return "jobs"
        if parts[0] == "tenchi" and parts[1:2] and parts[1] in _TOOL_REEXPORTS:
            return "tools"
        if parts[0] == "tenchi" and parts[1:2] and parts[1] in _EVALUATION_REEXPORTS:
            return "evaluations"
        return None
    if parts[1:2] == ("infra",):
        return "infra"
    if parts[1:3] == ("server", "context"):
        return "context"
    if parts[1:2] == ("server",):
        return "server"
    if parts[1:2] == ("shared",):
        return "shared"
    if parts[1:2] == ("features",) and len(parts) <= 3:
        return "feature"
    if parts[1:2] == ("features",) and len(parts) >= 4:
        return _FEATURE_KINDS.get(parts[3])
    return None
