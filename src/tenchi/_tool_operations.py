"""Renderer-independent application-tool snapshot operations."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from typing_extensions import TypedDict

from ._cli_results import AGENT_PROTOCOL_VERSION, AgentProtocolVersion
from ._manifest_target import load_manifest_group
from ._openapi_operations import (
    OperationError,
    project_path,
    read_git_snapshot,
)
from ._schema_compatibility import ChangeSeverity
from ._targets import DEFAULT_TOOLS_TARGET
from .compatibility import (
    CompatibilityChange,
    CompatibilityReport,
    CompatibilityStatus,
    analyze_tool_compatibility,
)
from .tools import TOOL_MANIFEST_VERSION, ToolGroup, ToolManifest, tool_manifest

_EMPTY_TOOL_MANIFEST = json.dumps(
    {"schema_version": TOOL_MANIFEST_VERSION, "tools": []}
)


class ToolListPayload(TypedDict):
    schema_version: AgentProtocolVersion
    root: str
    manifest: ToolManifest


class ToolChangePayload(TypedDict):
    severity: ChangeSeverity
    location: str
    message: str


class ToolCountsPayload(TypedDict):
    breaking: int
    additive: int
    metadata: int
    unknown: int


class ToolDiffPayload(TypedDict):
    schema_version: AgentProtocolVersion
    root: str
    baseline: str
    status: CompatibilityStatus
    compatible: bool
    counts: ToolCountsPayload
    changes: list[ToolChangePayload]


@dataclass(frozen=True, slots=True)
class ToolListResult:
    """Versioned registered-tool result shared by the CLI and MCP server."""

    root: str
    manifest: ToolManifest
    schema_version: AgentProtocolVersion = AGENT_PROTOCOL_VERSION

    def as_dict(self) -> ToolListPayload:
        return {
            "schema_version": self.schema_version,
            "root": self.root,
            "manifest": self.manifest,
        }


@dataclass(frozen=True, slots=True)
class ToolDiffResult:
    """Versioned tool compatibility result shared by CLI and MCP."""

    root: str
    baseline: str
    report: CompatibilityReport
    schema_version: AgentProtocolVersion = AGENT_PROTOCOL_VERSION

    def as_dict(self) -> ToolDiffPayload:
        return {
            "schema_version": self.schema_version,
            "root": self.root,
            "baseline": self.baseline,
            "status": self.report.status,
            "compatible": self.report.compatible,
            "counts": {
                "breaking": self.report.count("breaking"),
                "additive": self.report.count("additive"),
                "metadata": self.report.count("metadata"),
                "unknown": self.report.count("unknown"),
            },
            "changes": [
                {
                    "severity": change.severity,
                    "location": change.location,
                    "message": change.message,
                }
                for change in self.report.changes
            ],
        }


def load_tool_group(root: Path, target: str) -> ToolGroup:
    """Import *target* from *root* and return its Tenchi tool group."""
    return load_manifest_group(root, target, ToolGroup, default=DEFAULT_TOOLS_TARGET)


def tool_list_result(root: Path, group: ToolGroup) -> ToolListResult:
    """Return the registered application-tool manifest for *group*."""
    return ToolListResult(
        root=str(root.resolve()),
        manifest=tool_manifest(group),
    )


def tool_diff_result(
    root: Path,
    *,
    tools: str,
    snapshot: Path,
    ref: str | None,
    allow_missing_baseline: bool = False,
) -> ToolDiffResult:
    """Generate the tool manifest and compare it with a baseline."""
    if allow_missing_baseline and ref is None:
        raise OperationError("allow_missing_baseline requires a Git ref")
    resolved_root = root.resolve()
    current = tool_manifest(load_tool_group(resolved_root, tools))
    if ref is None:
        if snapshot.is_absolute():
            baseline_path = snapshot.resolve()
            try:
                baseline_path.relative_to(resolved_root)
            except ValueError as exc:
                raise OperationError(
                    "snapshot path must stay inside the application root"
                ) from exc
        else:
            baseline_path = project_path(resolved_root, str(snapshot))
        try:
            baseline_text = baseline_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise OperationError(
                f"could not read baseline {str(snapshot)!r}: {exc}"
            ) from exc
        baseline_label = str(snapshot)
        baseline_present = True
    else:
        baseline = read_git_snapshot(
            resolved_root,
            ref=ref,
            snapshot=snapshot,
            missing_text=_EMPTY_TOOL_MANIFEST if allow_missing_baseline else None,
        )
        baseline_text = baseline.text
        baseline_label = baseline.label
        baseline_present = baseline.present
    return compare_tool_baseline(
        resolved_root,
        baseline_text=baseline_text,
        baseline_label=baseline_label,
        current=current,
        baseline_present=baseline_present,
    )


def compare_tool_baseline(
    root: Path,
    *,
    baseline_text: str,
    baseline_label: str,
    current: ToolManifest,
    baseline_present: bool = True,
) -> ToolDiffResult:
    """Compare a generated application-tool manifest with serialized JSON."""
    try:
        baseline: object = json.loads(baseline_text)
    except json.JSONDecodeError as exc:
        raise OperationError(
            f"baseline {baseline_label!r} is not valid JSON "
            f"(line {exc.lineno}, column {exc.colno})"
        ) from exc
    except ValueError as exc:
        raise OperationError(
            f"baseline {baseline_label!r} is not valid JSON ({exc})"
        ) from exc
    try:
        report = analyze_tool_compatibility(baseline, current)
    except ValueError as exc:
        raise OperationError(
            f"could not compare baseline {baseline_label!r}: {exc}"
        ) from exc
    if not baseline_present:
        report = CompatibilityReport(
            changes=(
                *report.changes,
                CompatibilityChange(
                    severity="metadata",
                    location="tool manifest baseline",
                    message="historical baseline absent; first adoption recorded",
                ),
            )
        )
    return ToolDiffResult(
        root=str(root.resolve()),
        baseline=baseline_label,
        report=report,
    )
