"""CLI commands for evaluation runs, discovery, and policy snapshots."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from ._cli_output import fail, print_agent_json, render_operation_error
from ._evaluation_operations import (
    EvaluationDiffResult,
    compare_evaluation_baseline,
    discard_evaluation_output,
    evaluation_diff_result,
    evaluation_list_result,
    evaluation_run_result,
    load_evaluation_runner,
)
from ._openapi_operations import OperationError
from .compatibility import render_evaluation_compatibility_report
from .errors import ConfigurationError
from .evaluations import EvaluationManifest, evaluation_manifest
from .snapshots import (
    evaluation_snapshot_diff,
    render_evaluation_snapshot,
)


def list_evaluations(target: str, *, as_json: bool) -> int:
    try:
        with discard_evaluation_output():
            runner = load_evaluation_runner(Path.cwd(), target)
            result = evaluation_list_result(Path.cwd(), target, runner)
    except (OperationError, ConfigurationError) as exc:
        return render_operation_error(
            operation="eval.list",
            code=(
                "TENCHI_CLI_TARGET_LOAD_FAILED"
                if isinstance(exc, OperationError)
                else "TENCHI_CLI_CONFIGURATION_INVALID"
            ),
            message=(
                "Could not load the configured evaluation target."
                if isinstance(exc, OperationError)
                else "The evaluation configuration is invalid."
            ),
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi eval list: {exc}",
        )

    if as_json:
        print_agent_json("evaluation_list", result.as_dict())
        return 0
    if not result.evaluations:
        print("No evaluations are registered.")
        return 0
    width = max(len(item.name) for item in result.evaluations)
    for item in result.evaluations:
        metric_names = ", ".join(metric.name for metric in item.metrics)
        description = f"  {item.description}" if item.description else ""
        print(
            f"{item.name:<{width}}  {item.kind}  "
            f"{len(item.cases)} cases  metrics: {metric_names}{description}"
        )
    return 0


def evaluation_snapshot(
    target: str,
    *,
    write: str | None,
    check: str | None,
    diff: str | None,
    diff_ref: str | None,
    snapshot: str | None,
    diff_format: str,
    allow_missing_baseline: bool,
) -> int:
    as_json = diff_format == "json"
    if diff is None and diff_ref is None and diff_format != "text":
        return render_operation_error(
            operation="eval.snapshot",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--diff-format requires --diff or --diff-ref.",
            details=None,
            as_json=as_json,
            human_message=(
                "tenchi eval snapshot: --diff-format requires --diff or --diff-ref"
            ),
        )
    if snapshot is not None and diff_ref is None:
        return render_operation_error(
            operation="eval.snapshot",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--snapshot requires --diff-ref.",
            details=None,
            as_json=as_json,
            human_message="tenchi eval snapshot: --snapshot requires --diff-ref",
        )
    if allow_missing_baseline and diff_ref is None:
        return render_operation_error(
            operation="eval.snapshot",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--allow-missing-baseline requires --diff-ref.",
            details=None,
            as_json=as_json,
            human_message=(
                "tenchi eval snapshot: --allow-missing-baseline requires --diff-ref"
            ),
        )

    try:
        with discard_evaluation_output():
            runner = load_evaluation_runner(Path.cwd(), target)
            manifest = evaluation_manifest(runner.evaluations)
    except (OperationError, ConfigurationError) as exc:
        return render_operation_error(
            operation="eval.snapshot",
            code=(
                "TENCHI_CLI_TARGET_LOAD_FAILED"
                if isinstance(exc, OperationError)
                else "TENCHI_CLI_CONFIGURATION_INVALID"
            ),
            message=(
                "Could not load the configured evaluation target."
                if isinstance(exc, OperationError)
                else "The evaluation configuration is invalid."
            ),
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi eval snapshot: {exc}",
        )

    rendered = render_evaluation_snapshot(manifest)
    if write is not None:
        try:
            Path(write).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            fail(f"tenchi eval snapshot: could not write snapshot {write!r}: {exc}")
            return 1
        print(f"Wrote {write}")
        return 0
    if check is not None:
        return _check_evaluation_snapshot(Path(check), rendered, manifest)
    if diff is not None:
        return _diff_evaluation_snapshot(
            Path(diff),
            manifest,
            output_format=diff_format,
        )
    if diff_ref is not None:
        try:
            result = evaluation_diff_result(
                Path.cwd(),
                evaluations=target,
                snapshot=Path(snapshot or "evaluations.json"),
                ref=diff_ref,
                allow_missing_baseline=allow_missing_baseline,
            )
        except OperationError as exc:
            return render_operation_error(
                operation="eval.snapshot",
                code="TENCHI_CLI_OPERATION_FAILED",
                message="Could not compare the evaluation-policy baseline.",
                details=None,
                as_json=as_json,
                human_message=f"tenchi eval snapshot: {exc}",
            )
        return _render_evaluation_diff(result, output_format=diff_format)
    sys.stdout.write(rendered)
    return 0


def _check_evaluation_snapshot(
    path: Path,
    rendered: str,
    current: EvaluationManifest,
) -> int:
    try:
        expected = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"tenchi eval snapshot: could not read snapshot {str(path)!r}: {exc}")
        fail(
            f"Rerun the same command with --write {path} instead of --check "
            "to create it."
        )
        return 1
    if expected == rendered:
        print(f"Evaluation snapshot matches {path}")
        return 0

    fail(f"tenchi eval snapshot: snapshot differs: {path}")
    try:
        result = compare_evaluation_baseline(
            Path.cwd(),
            baseline_text=expected,
            baseline_label=str(path),
            current=current,
        )
    except OperationError as exc:
        fail(f"  - {exc}")
    else:
        for change in result.report.changes:
            fail(f"  - [{change.severity}] {change.location}: {change.message}")
    diff = evaluation_snapshot_diff(expected, rendered, snapshot_path=str(path))
    if diff:
        print(file=sys.stderr)
        print(diff, file=sys.stderr, end="" if diff.endswith("\n") else "\n")
    print(file=sys.stderr)
    fail(
        f"Run the same command with --write {path} instead of --check "
        "to accept this change."
    )
    return 1


def _diff_evaluation_snapshot(
    path: Path,
    current: EvaluationManifest,
    *,
    output_format: str,
) -> int:
    try:
        baseline_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return render_operation_error(
            operation="eval.snapshot",
            code="TENCHI_CLI_SNAPSHOT_READ_FAILED",
            message="Could not read the evaluation-policy baseline.",
            details={"path": str(path)},
            as_json=output_format == "json",
            human_message=(
                f"tenchi eval snapshot: could not read baseline {str(path)!r}: {exc}"
            ),
        )
    try:
        result = compare_evaluation_baseline(
            Path.cwd(),
            baseline_text=baseline_text,
            baseline_label=str(path),
            current=current,
        )
    except OperationError as exc:
        return render_operation_error(
            operation="eval.snapshot",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not compare the evaluation-policy baseline.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi eval snapshot: {exc}",
        )
    return _render_evaluation_diff(result, output_format=output_format)


def _render_evaluation_diff(
    result: EvaluationDiffResult,
    *,
    output_format: str,
) -> int:
    if output_format == "json":
        print_agent_json("evaluation_diff", result.as_dict())
    else:
        sys.stdout.write(
            render_evaluation_compatibility_report(
                result.report,
                baseline_path=result.baseline,
            )
        )
    return 0 if result.report.compatible else 1


def run_evaluations(
    target: str,
    name: str | None,
    *,
    concurrency: int | None,
    timeout: float | None,
    as_json: bool,
) -> int:
    try:
        with discard_evaluation_output():
            runner = load_evaluation_runner(Path.cwd(), target)
            result = asyncio.run(
                evaluation_run_result(
                    Path.cwd(),
                    target,
                    runner,
                    name=name,
                    concurrency=concurrency,
                    timeout=timeout,
                )
            )
    except (OperationError, ConfigurationError) as exc:
        return render_operation_error(
            operation="eval.run",
            code=(
                "TENCHI_CLI_TARGET_LOAD_FAILED"
                if isinstance(exc, OperationError)
                else "TENCHI_CLI_CONFIGURATION_INVALID"
            ),
            message=(
                "Could not load the configured evaluation target."
                if isinstance(exc, OperationError)
                else "The evaluation configuration is invalid."
            ),
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi eval run: {exc}",
        )

    if as_json:
        print_agent_json("evaluation_run", result.as_dict())
    elif result.error is not None:
        fail(f"tenchi eval run: [{result.error.code}] {result.error.message}")
    else:
        for item in result.evaluations:
            status = "passed" if item.ok else "failed"
            print(
                f"[{status}] {item.name} ({len(item.cases)} cases in "
                f"{item.duration_seconds:.2f}s)"
            )
            for metric in item.metrics:
                average = (
                    "unavailable" if metric.average is None else f"{metric.average:.3f}"
                )
                metric_status = "passed" if metric.passed else "failed"
                print(
                    f"  [{metric_status}] {metric.name}: {average} "
                    f"(threshold {metric.threshold:.3f}, "
                    f"{metric.samples} samples)"
                )
            for case in item.cases:
                if case.status != "completed":
                    print(
                        f"  [{case.status}] {case.name} "
                        f"[{case.failure_code or 'EVALUATION_FAILED'}]"
                    )
            if not item.budget.passed:
                reason = (
                    "exceeded"
                    if item.budget.status == "exceeded"
                    else "could not be verified"
                )
                print(f"  [failed] declared token or cost budget {reason}")
        summary = "passed" if result.ok else "failed"
        print()
        print(
            f"eval: {summary} ({len(result.evaluations)} evaluations in "
            f"{result.duration_seconds:.2f}s)"
        )
    return 0 if result.ok else 1
