"""Graph records, deterministic evidence selection, and wire payloads."""

from __future__ import annotations

import ast
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, cast

from typing_extensions import TypedDict

from ._cli_results import (
    AGENT_PROTOCOL_VERSION,
    AgentProtocolVersion,
    DiagnosticPayload,
    DiagnosticResult,
)

type AppMapNodeKind = Literal[
    "feature",
    "contract",
    "route",
    "job",
    "task",
    "tool",
    "evaluation",
    "use-case",
    "policy",
    "port",
    "adapter",
    "context",
    "entrypoint",
    "test",
]
type AppMapNodeStatus = Literal["declared", "registered"]
type AppMapEdgeKind = Literal[
    "owns",
    "binds",
    "depends-on",
    "implements",
    "authorizes",
    "contains-test",
]
type AppMapConfidence = Literal["exact", "inferred"]
type AppMapDetailValue = (
    str | int | float | bool | tuple[str, ...] | tuple[int, ...] | None
)
type AppMapDetailPayloadValue = str | int | float | bool | list[str] | list[int] | None


class AppMapSourcePayload(TypedDict):
    path: str
    line: int | None
    symbol: str | None


class AppMapNodePayload(TypedDict):
    id: str
    kind: AppMapNodeKind
    name: str
    feature: str | None
    source: AppMapSourcePayload
    status: AppMapNodeStatus
    details: dict[str, AppMapDetailPayloadValue]


class AppMapEdgePayload(TypedDict):
    kind: AppMapEdgeKind
    source: str
    target: str
    evidence: AppMapSourcePayload
    confidence: AppMapConfidence


class AppMapUnresolvedPayload(TypedDict):
    code: str
    message: str
    source: AppMapSourcePayload


class AppMapSummaryPayload(TypedDict):
    features: int
    contracts: int
    routes: int
    jobs: int
    tasks: int
    tools: int
    evaluations: int
    use_cases: int
    policies: int
    ports: int
    adapters: int
    contexts: int
    entrypoints: int
    tests: int
    diagnostics: int
    unresolved: int


class AppMapPayload(TypedDict):
    schema_version: AgentProtocolVersion
    root: str
    summary: AppMapSummaryPayload
    nodes: list[AppMapNodePayload]
    edges: list[AppMapEdgePayload]
    diagnostics: list[DiagnosticPayload]
    unresolved: list[AppMapUnresolvedPayload]


app_map_node_kinds: tuple[AppMapNodeKind, ...] = (
    "feature",
    "contract",
    "route",
    "job",
    "task",
    "tool",
    "evaluation",
    "use-case",
    "policy",
    "port",
    "adapter",
    "context",
    "entrypoint",
    "test",
)


@dataclass(frozen=True, slots=True)
class AppMapSource:
    """Project-relative source evidence for a graph item."""

    path: str
    line: int | None = None
    symbol: str | None = None

    def as_dict(self) -> AppMapSourcePayload:
        return {"path": self.path, "line": self.line, "symbol": self.symbol}


@dataclass(frozen=True, slots=True)
class AppMapNode:
    """One application concept discovered from structure or route binding."""

    id: str
    kind: AppMapNodeKind
    name: str
    source: AppMapSource
    status: AppMapNodeStatus
    feature: str | None = None
    details: tuple[tuple[str, AppMapDetailValue], ...] = ()

    def as_dict(self) -> AppMapNodePayload:
        details: dict[str, AppMapDetailPayloadValue] = {}
        for key, value in self.details:
            details[key] = (
                cast(AppMapDetailPayloadValue, list(value))
                if isinstance(value, tuple)
                else value
            )
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.name,
            "feature": self.feature,
            "source": self.source.as_dict(),
            "status": self.status,
            "details": details,
        }


@dataclass(frozen=True, slots=True)
class AppMapEdge:
    """One directed relationship with the source that proves it."""

    kind: AppMapEdgeKind
    source: str
    target: str
    evidence: AppMapSource
    confidence: AppMapConfidence

    def as_dict(self) -> AppMapEdgePayload:
        return {
            "kind": self.kind,
            "source": self.source,
            "target": self.target,
            "evidence": self.evidence.as_dict(),
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class AppMapUnresolvedReference:
    """A relationship the analyzer could not resolve into graph nodes."""

    code: str
    message: str
    source: AppMapSource

    def as_dict(self) -> AppMapUnresolvedPayload:
        return {
            "code": self.code,
            "message": self.message,
            "source": self.source.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class AppMapSummary:
    """Aggregate counts for a complete or projected application graph."""

    features: int
    contracts: int
    routes: int
    jobs: int
    tasks: int
    tools: int
    evaluations: int
    use_cases: int
    policies: int
    ports: int
    adapters: int
    contexts: int
    entrypoints: int
    tests: int
    diagnostics: int
    unresolved: int

    def as_dict(self) -> AppMapSummaryPayload:
        return {
            "features": self.features,
            "contracts": self.contracts,
            "routes": self.routes,
            "jobs": self.jobs,
            "tasks": self.tasks,
            "tools": self.tools,
            "evaluations": self.evaluations,
            "use_cases": self.use_cases,
            "policies": self.policies,
            "ports": self.ports,
            "adapters": self.adapters,
            "contexts": self.contexts,
            "entrypoints": self.entrypoints,
            "tests": self.tests,
            "diagnostics": self.diagnostics,
            "unresolved": self.unresolved,
        }


@dataclass(frozen=True, slots=True)
class AppMapResult:
    """Versioned source-backed graph for one Tenchi application."""

    root: str
    summary: AppMapSummary
    nodes: tuple[AppMapNode, ...]
    edges: tuple[AppMapEdge, ...]
    diagnostics: tuple[DiagnosticResult, ...]
    unresolved: tuple[AppMapUnresolvedReference, ...]
    schema_version: AgentProtocolVersion = AGENT_PROTOCOL_VERSION

    def as_dict(self) -> AppMapPayload:
        return {
            "schema_version": self.schema_version,
            "root": self.root,
            "summary": self.summary.as_dict(),
            "nodes": [node.as_dict() for node in self.nodes],
            "edges": [edge.as_dict() for edge in self.edges],
            "diagnostics": [item.as_dict() for item in self.diagnostics],
            "unresolved": [item.as_dict() for item in self.unresolved],
        }


@dataclass(frozen=True, slots=True)
class SymbolRef:
    module: str
    symbol: str | None


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    module: str
    path: Path
    relative: str
    feature: str | None
    tree: ast.Module
    imports: Mapping[str, SymbolRef]


@dataclass(frozen=True, slots=True)
class ContractRecord:
    node_id: str
    module: str
    symbol: str
    method: str | None
    path: str | None
    contract_name: str | None


@dataclass(frozen=True, slots=True)
class RouteBinding:
    contract: SymbolRef | None
    use_case: SymbolRef | None
    source: AppMapSource


@dataclass(frozen=True, slots=True)
class TaskRecord:
    node_id: str
    module: str
    symbol: str
    name: str | None
    use_case: SymbolRef | None
    source: AppMapSource


@dataclass(frozen=True, slots=True)
class JobRecord:
    node_id: str
    module: str
    symbol: str
    name: str | None
    source: AppMapSource


@dataclass(frozen=True, slots=True)
class ToolRecord:
    node_id: str
    module: str
    symbol: str
    name: str | None
    source: AppMapSource


@dataclass(frozen=True, slots=True)
class EvaluationRecord:
    node_id: str
    module: str
    symbol: str
    name: str | None
    source: AppMapSource


@dataclass(frozen=True, slots=True)
class ImportBinding:
    reference: SymbolRef
    line: int


class GraphBuilder:
    def __init__(self) -> None:
        self.nodes: dict[str, AppMapNode] = {}
        self.symbol_nodes: dict[tuple[str, str], str] = {}
        self.edges: dict[tuple[str, str, str], AppMapEdge] = {}
        self.unresolved: list[AppMapUnresolvedReference] = []

    def add_node(
        self, node: AppMapNode, *, module: str | None = None, symbol: str | None = None
    ) -> None:
        existing = self.nodes.get(node.id)
        if existing is not None and existing.source != node.source:
            self.unresolved.append(
                AppMapUnresolvedReference(
                    code="TENCHI_MAP_DUPLICATE_NODE_ID",
                    message=f"multiple declarations resolve to {node.id}",
                    source=node.source,
                )
            )
            return
        self.nodes[node.id] = node
        if module is not None and symbol is not None:
            self.symbol_nodes[(module, symbol)] = node.id

    def register(self, node_id: str) -> None:
        node = self.nodes.get(node_id)
        if node is not None and node.status != "registered":
            self.nodes[node_id] = replace(node, status="registered")

    def update_details(
        self,
        node_id: str,
        details: tuple[tuple[str, AppMapDetailValue], ...],
    ) -> None:
        node = self.nodes.get(node_id)
        if node is not None:
            self.nodes[node_id] = replace(node, details=details)

    def add_edge(self, edge: AppMapEdge) -> None:
        key = (edge.kind, edge.source, edge.target)
        existing = self.edges.get(key)
        if existing is None or _edge_evidence_rank(edge) < _edge_evidence_rank(
            existing
        ):
            self.edges[key] = edge

    def add_unresolved(self, code: str, message: str, source: AppMapSource) -> None:
        self.unresolved.append(
            AppMapUnresolvedReference(code=code, message=message, source=source)
        )


def _add_summary_count(kind: AppMapNodeKind, counts: dict[AppMapNodeKind, int]) -> None:
    counts[kind] = counts.get(kind, 0) + 1


def _edge_evidence_rank(edge: AppMapEdge) -> tuple[int, str, int]:
    return (
        0 if edge.confidence == "exact" else 1,
        edge.evidence.path,
        edge.evidence.line if edge.evidence.line is not None else sys.maxsize,
    )


def summarize(
    nodes: Sequence[AppMapNode],
    diagnostics: Sequence[DiagnosticResult],
    unresolved: Sequence[AppMapUnresolvedReference],
) -> AppMapSummary:
    counts: dict[AppMapNodeKind, int] = {}
    for node in nodes:
        _add_summary_count(node.kind, counts)
    return AppMapSummary(
        features=counts.get("feature", 0),
        contracts=counts.get("contract", 0),
        routes=counts.get("route", 0),
        jobs=counts.get("job", 0),
        tasks=counts.get("task", 0),
        tools=counts.get("tool", 0),
        evaluations=counts.get("evaluation", 0),
        use_cases=counts.get("use-case", 0),
        policies=counts.get("policy", 0),
        ports=counts.get("port", 0),
        adapters=counts.get("adapter", 0),
        contexts=counts.get("context", 0),
        entrypoints=counts.get("entrypoint", 0),
        tests=counts.get("test", 0),
        diagnostics=len(diagnostics),
        unresolved=len(unresolved),
    )


def node_details(
    **values: AppMapDetailValue,
) -> tuple[tuple[str, AppMapDetailValue], ...]:
    return tuple(
        sorted((key, value) for key, value in values.items() if value is not None)
    )


def symbol_id(
    kind: AppMapNodeKind, feature: str | None, module: str, symbol: str
) -> str:
    owner = f"{feature}." if feature is not None else f"{module}."
    return f"{kind}:{owner}{symbol}"


def feature_id(feature: str) -> str:
    return f"feature:{feature}"


def node_feature(node_id: str | None, builder: GraphBuilder) -> str | None:
    if node_id is None:
        return None
    node = builder.nodes.get(node_id)
    return node.feature if node is not None else None
