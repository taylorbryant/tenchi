"""Repository-owned requirements for the historical verification receipt."""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from ._composition import optional_targets_absent_at_ref
from ._openapi_operations import OperationError, project_path, read_git_snapshot
from ._targets import (
    DEFAULT_EVALUATIONS_TARGET,
    DEFAULT_JOBS_TARGET,
    DEFAULT_TOOLS_TARGET,
    optional_target_absent,
    present_module_path,
)

VERIFICATION_POLICY_PATH = "tenchi.toml"
VERIFICATION_POLICY_SCHEMA_VERSION = 1

type VerificationEvidenceStage = Literal[
    "check",
    "architecture",
    "openapi",
    "jobs",
    "tools",
    "evaluations",
]
type VerificationRequirement = Literal[
    "required",
    "disabled",
    "not_configured",
]
type VerificationPolicySource = Literal["repository", "default"]
type VerificationPolicyChangeSeverity = Literal[
    "breaking",
    "strengthening",
    "metadata",
]

VERIFICATION_EVIDENCE_STAGES: tuple[VerificationEvidenceStage, ...] = (
    "check",
    "architecture",
    "openapi",
    "jobs",
    "tools",
    "evaluations",
)

# ``stage -> (requested target, convention default)`` for the stages whose
# composition module is optional. The built-in policy requires such a stage
# only while its default module exists.
type OptionalStageTargets = Mapping[VerificationEvidenceStage, tuple[str, str]]


@dataclass(frozen=True, slots=True)
class VerificationPolicy:
    """One parsed policy, or Tenchi's strict built-in policy."""

    source: VerificationPolicySource
    requirements: tuple[tuple[VerificationEvidenceStage, VerificationRequirement], ...]

    def requirement(
        self,
        stage: VerificationEvidenceStage,
    ) -> VerificationRequirement:
        for name, requirement in self.requirements:
            if name == stage:
                return requirement
        raise AssertionError(f"unknown verification stage {stage!r}")


@dataclass(frozen=True, slots=True)
class VerificationPolicyChange:
    """A directional change from the historical policy to the current one."""

    severity: VerificationPolicyChangeSeverity
    stage: VerificationEvidenceStage | None
    message: str


@dataclass(frozen=True, slots=True)
class VerificationPolicyComparison:
    """Current and historical policy declarations tied to one Git baseline."""

    path: str
    baseline: str
    current: VerificationPolicy
    historical: VerificationPolicy
    changes: tuple[VerificationPolicyChange, ...]

    @property
    def compatible(self) -> bool:
        return not any(change.severity == "breaking" for change in self.changes)

    def enforced(self, stage: VerificationEvidenceStage) -> bool:
        """Keep a historical requirement active while a weakening is reviewed."""
        return (
            self.current.requirement(stage) == "required"
            or self.historical.requirement(stage) == "required"
        )


def optional_stage_targets(
    *, jobs: str, tools: str, evaluations: str
) -> OptionalStageTargets:
    """Pair configured targets with the only targets that may be absent."""
    return {
        "jobs": (jobs, DEFAULT_JOBS_TARGET),
        "tools": (tools, DEFAULT_TOOLS_TARGET),
        "evaluations": (evaluations, DEFAULT_EVALUATIONS_TARGET),
    }


def current_verification_policy(
    root: Path, optional_targets: OptionalStageTargets | None
) -> tuple[Path, VerificationPolicy]:
    """Resolve and parse the working-tree policy without Git or app imports."""
    path = project_path(root, VERIFICATION_POLICY_PATH, label="verification policy")
    return path, _read_current_policy(
        path, unconfigured=unconfigured_stages(root, optional_targets)
    )


def verification_policy_comparison(
    root: Path,
    *,
    ref: str,
    optional_targets: OptionalStageTargets | None = None,
) -> VerificationPolicyComparison:
    """Load the current policy and compare it with *ref* directionally.

    *optional_targets* names the stages whose composition module may be
    absent. When a repository has no ``tenchi.toml``, the built-in policy
    requires such a stage only while its module exists, in the working tree
    for the current policy and at *ref* for the historical one.
    """
    resolved_root = root.resolve()
    path, current = current_verification_policy(resolved_root, optional_targets)
    snapshot = read_git_snapshot(
        resolved_root,
        ref=ref,
        snapshot=path,
        missing_text="",
    )
    historical = (
        _parse_policy(snapshot.text, label=snapshot.label)
        if snapshot.present
        else _default_policy(
            unconfigured_stages(resolved_root, optional_targets, ref=ref)
        )
    )
    return VerificationPolicyComparison(
        path=VERIFICATION_POLICY_PATH,
        baseline=snapshot.label,
        current=current,
        historical=historical,
        changes=_compare_policies(historical, current),
    )


def default_verification_policy(
    *,
    unconfigured: Iterable[VerificationEvidenceStage] = (),
) -> VerificationPolicy:
    """Return the fail-closed policy used when policy evidence is unavailable.

    *unconfigured* stages are recorded as ``not_configured`` instead of
    ``required``; every other stage stays required.
    """
    return _default_policy(unconfigured)


def unconfigured_stages(
    root: Path,
    optional_targets: OptionalStageTargets | None,
    *,
    ref: str | None = None,
) -> frozenset[VerificationEvidenceStage]:
    """Return the optional stages whose default module is absent.

    Without *ref* the working tree is inspected; with *ref* the module's
    presence at that commit decides.
    """
    if optional_targets is None:
        return frozenset()
    if ref is not None:
        return optional_targets_absent_at_ref(root, ref=ref, targets=optional_targets)
    return frozenset(
        stage
        for stage, (target, default) in optional_targets.items()
        if optional_target_absent(root, target, default)
    )


def undeclared_composed_stages(
    root: Path,
    policy: VerificationPolicy,
    optional_targets: OptionalStageTargets | None,
) -> tuple[tuple[VerificationEvidenceStage, str], ...]:
    """Return the stages a repository policy omits although their module exists.

    ``not_configured`` is only honest while nothing composes the boundary. A
    committed policy that omits a stage whose module is present would silently
    skip its historical comparison, so verification reports each one with the
    fix. An explicit ``false`` remains a deliberate skip.
    """
    if optional_targets is None or policy.source != "repository":
        return ()
    findings: list[tuple[VerificationEvidenceStage, str]] = []
    for stage, (target, default) in optional_targets.items():
        if policy.requirement(stage) != "not_configured":
            continue
        if optional_target_absent(root, target, default):
            continue
        module = present_module_path(root, target) if target == default else None
        composed_by = module.as_posix() if module is not None else target
        findings.append(
            (
                stage,
                f"{composed_by} composes {stage} but {VERIFICATION_POLICY_PATH} "
                f"does not declare the {stage} stage; set {stage} = true under "
                "[verify], or false to skip it deliberately",
            )
        )
    return tuple(findings)


def _read_current_policy(
    path: Path,
    *,
    unconfigured: Iterable[VerificationEvidenceStage] = (),
) -> VerificationPolicy:
    if not path.exists():
        return _default_policy(unconfigured)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise OperationError(
            f"could not read verification policy {VERIFICATION_POLICY_PATH!r}: {exc}"
        ) from exc
    return _parse_policy(text, label=VERIFICATION_POLICY_PATH)


def _parse_policy(text: str, *, label: str) -> VerificationPolicy:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise OperationError(
            f"verification policy {label!r} is not valid TOML ({exc})"
        ) from exc

    unknown_top_level = sorted(set(raw) - {"schema_version", "verify"})
    if unknown_top_level:
        raise OperationError(
            f"verification policy {label!r} has unknown top-level keys: "
            f"{', '.join(unknown_top_level)}"
        )
    version = raw.get("schema_version")
    if type(version) is not int or version != VERIFICATION_POLICY_SCHEMA_VERSION:
        raise OperationError(
            f"verification policy {label!r} must declare "
            f"schema_version = {VERIFICATION_POLICY_SCHEMA_VERSION}"
        )
    verify = raw.get("verify")
    if not isinstance(verify, Mapping):
        raise OperationError(
            f"verification policy {label!r} must contain a [verify] table"
        )
    raw_verify = cast(Mapping[object, object], verify)
    if not all(isinstance(key, str) for key in raw_verify):
        raise OperationError(
            f"verification policy {label!r} contains a non-string verify key"
        )
    configured = cast(Mapping[str, object], raw_verify)
    unknown_stages = sorted(set(configured) - set(VERIFICATION_EVIDENCE_STAGES))
    if unknown_stages:
        raise OperationError(
            f"verification policy {label!r} has unknown verify stages: "
            f"{', '.join(unknown_stages)}"
        )

    requirements: list[tuple[VerificationEvidenceStage, VerificationRequirement]] = []
    for stage in VERIFICATION_EVIDENCE_STAGES:
        value = configured.get(stage)
        if value is None and stage not in configured:
            requirement: VerificationRequirement = "not_configured"
        elif type(value) is bool:
            requirement = "required" if value else "disabled"
        else:
            raise OperationError(
                f"verification policy {label!r} stage {stage!r} must be a boolean"
            )
        requirements.append((stage, requirement))
    return VerificationPolicy(
        source="repository",
        requirements=tuple(requirements),
    )


def _default_policy(
    unconfigured: Iterable[VerificationEvidenceStage] = (),
) -> VerificationPolicy:
    absent = frozenset(unconfigured)
    return VerificationPolicy(
        source="default",
        requirements=tuple(
            (stage, "not_configured" if stage in absent else "required")
            for stage in VERIFICATION_EVIDENCE_STAGES
        ),
    )


def _compare_policies(
    historical: VerificationPolicy,
    current: VerificationPolicy,
) -> tuple[VerificationPolicyChange, ...]:
    changes: list[VerificationPolicyChange] = []
    if historical.source == "default" and current.source == "repository":
        changes.append(
            VerificationPolicyChange(
                severity="metadata",
                stage=None,
                message="repository verification policy added",
            )
        )
    elif historical.source == "repository" and current.source == "default":
        changes.append(
            VerificationPolicyChange(
                severity="breaking",
                stage=None,
                message="repository verification policy removed",
            )
        )

    for stage in VERIFICATION_EVIDENCE_STAGES:
        before = historical.requirement(stage)
        after = current.requirement(stage)
        if before == after:
            continue
        if before == "required" and after != "required":
            severity: VerificationPolicyChangeSeverity = "breaking"
            message = f"required {stage} evidence became {after}"
        elif before != "required" and after == "required":
            severity = "strengthening"
            message = f"{stage} evidence became required"
        else:
            severity = "metadata"
            message = f"{stage} evidence changed from {before} to {after}"
        changes.append(
            VerificationPolicyChange(
                severity=severity,
                stage=stage,
                message=message,
            )
        )
    return tuple(changes)


__all__ = [
    "VERIFICATION_EVIDENCE_STAGES",
    "VERIFICATION_POLICY_PATH",
    "VERIFICATION_POLICY_SCHEMA_VERSION",
    "OptionalStageTargets",
    "VerificationEvidenceStage",
    "VerificationPolicy",
    "VerificationPolicyChange",
    "VerificationPolicyChangeSeverity",
    "VerificationPolicyComparison",
    "VerificationPolicySource",
    "VerificationRequirement",
    "current_verification_policy",
    "default_verification_policy",
    "optional_stage_targets",
    "unconfigured_stages",
    "undeclared_composed_stages",
    "verification_policy_comparison",
]
