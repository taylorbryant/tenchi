"""CLI commands for job and tool manifests and their historical comparisons."""

from __future__ import annotations

import sys
from contextlib import redirect_stdout
from pathlib import Path

from ._cli_output import fail, print_agent_json, render_operation_error
from ._job_operations import (
    compare_job_baseline,
    job_list_result,
    load_job_group,
)
from ._manifest_target import MissingCapabilityError
from ._openapi_operations import (
    OperationError,
    read_git_snapshot,
)
from ._tool_operations import (
    compare_tool_baseline,
    load_tool_group,
    tool_list_result,
)
from .compatibility import (
    render_job_compatibility_report,
    render_tool_compatibility_report,
)
from .jobs import JOB_MANIFEST_VERSION, JobManifest, job_manifest
from .snapshots import (
    job_snapshot_diff,
    render_job_snapshot,
    render_tool_snapshot,
    tool_snapshot_diff,
)
from .tools import TOOL_MANIFEST_VERSION, ToolManifest, tool_manifest


def run_jobs_command(
    target: str,
    *,
    as_json: bool,
    write: str | None,
    check: str | None,
    diff: str | None,
    diff_ref: str | None,
    snapshot: str | None,
    diff_format: str,
    allow_missing_baseline: bool,
) -> int:
    structured = as_json or diff_format == "json"
    has_snapshot_mode = any(
        value is not None for value in (write, check, diff, diff_ref)
    )
    if as_json and has_snapshot_mode:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message=(
                "--json cannot be combined with snapshot write, check, or diff modes."
            ),
            details=None,
            as_json=True,
            human_message=(
                "tenchi jobs: --json cannot be combined with snapshot write, "
                "check, or diff modes"
            ),
        )
    if diff is None and diff_ref is None and diff_format != "text":
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--diff-format requires --diff or --diff-ref.",
            details=None,
            as_json=structured,
            human_message="tenchi jobs: --diff-format requires --diff or --diff-ref",
        )
    if snapshot is not None and diff_ref is None:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--snapshot requires --diff-ref.",
            details=None,
            as_json=structured,
            human_message="tenchi jobs: --snapshot requires --diff-ref",
        )
    if allow_missing_baseline and diff_ref is None:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--allow-missing-baseline requires --diff-ref.",
            details=None,
            as_json=structured,
            human_message=("tenchi jobs: --allow-missing-baseline requires --diff-ref"),
        )

    try:
        with redirect_stdout(sys.stderr):
            group = load_job_group(Path.cwd(), target)
            manifest = job_manifest(group)
    except OperationError as exc:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message=str(exc)
            if isinstance(exc, MissingCapabilityError)
            else "Could not load the configured background-job target.",
            details={"target": target, "next_step": exc.preview}
            if isinstance(exc, MissingCapabilityError)
            else {"target": target},
            as_json=structured,
            human_message=f"tenchi jobs: {exc}",
        )

    rendered = render_job_snapshot(manifest)
    if write is not None:
        try:
            Path(write).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            fail(f"tenchi jobs: could not write snapshot {write!r}: {exc}")
            return 1
        print(f"Wrote {write}")
        return 0
    if check is not None:
        return _check_job_snapshot(Path(check), rendered, manifest)
    if diff is not None:
        return _diff_job_snapshot(Path(diff), manifest, output_format=diff_format)
    if diff_ref is not None:
        return _diff_job_ref(
            diff_ref,
            Path(snapshot or "jobs.json"),
            manifest,
            output_format=diff_format,
            allow_missing_baseline=allow_missing_baseline,
        )
    if as_json:
        print_agent_json("job_list", job_list_result(Path.cwd(), group).as_dict())
    else:
        sys.stdout.write(rendered)
    return 0


def _check_job_snapshot(
    path: Path,
    rendered: str,
    current: JobManifest,
) -> int:
    try:
        expected = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"tenchi jobs: could not read snapshot {str(path)!r}: {exc}")
        fail(
            f"Rerun the same command with --write {path} instead of --check "
            "to create it."
        )
        return 1
    if expected == rendered:
        print(f"Job snapshot matches {path}")
        return 0

    fail(f"tenchi jobs: snapshot differs: {path}")
    try:
        result = compare_job_baseline(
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
    rendered_diff = job_snapshot_diff(expected, rendered, snapshot_path=str(path))
    if rendered_diff:
        print(file=sys.stderr)
        print(
            rendered_diff,
            file=sys.stderr,
            end="" if rendered_diff.endswith("\n") else "\n",
        )
    print(file=sys.stderr)
    fail(
        f"Review compatibility with --diff {path} in place of --check. "
        f"Use --write {path} only after reviewing the changes."
    )
    return 1


def _diff_job_snapshot(
    path: Path,
    current: JobManifest,
    *,
    output_format: str,
) -> int:
    try:
        baseline_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_SNAPSHOT_READ_FAILED",
            message="Could not read the background-job baseline.",
            details={"path": str(path)},
            as_json=output_format == "json",
            human_message=(
                f"tenchi jobs: could not read baseline {str(path)!r}: {exc}"
            ),
        )
    return _compare_job_baseline(
        baseline_text,
        baseline_label=str(path),
        current=current,
        output_format=output_format,
    )


def _diff_job_ref(
    ref: str,
    snapshot: Path,
    current: JobManifest,
    *,
    output_format: str,
    allow_missing_baseline: bool,
) -> int:
    try:
        baseline = read_git_snapshot(
            Path.cwd(),
            ref=ref,
            snapshot=snapshot,
            missing_text=(
                render_job_snapshot(
                    {"schema_version": JOB_MANIFEST_VERSION, "jobs": []}
                )
                if allow_missing_baseline
                else None
            ),
        )
    except OperationError as exc:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not read the background-job baseline from Git.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi jobs: {exc}",
        )
    return _compare_job_baseline(
        baseline.text,
        baseline_label=baseline.label,
        current=current,
        output_format=output_format,
        baseline_present=baseline.present,
    )


def _compare_job_baseline(
    baseline_text: str,
    *,
    baseline_label: str,
    current: JobManifest,
    output_format: str,
    baseline_present: bool = True,
) -> int:
    try:
        result = compare_job_baseline(
            Path.cwd(),
            baseline_text=baseline_text,
            baseline_label=baseline_label,
            current=current,
            baseline_present=baseline_present,
        )
    except OperationError as exc:
        return render_operation_error(
            operation="jobs",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not compare the background-job baseline.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi jobs: {exc}",
        )
    if output_format == "json":
        print_agent_json("job_diff", result.as_dict())
    else:
        sys.stdout.write(
            render_job_compatibility_report(
                result.report,
                baseline_path=baseline_label,
            )
        )
    return 0 if result.report.compatible else 1


def run_tools_command(
    target: str,
    *,
    as_json: bool,
    write: str | None,
    check: str | None,
    diff: str | None,
    diff_ref: str | None,
    snapshot: str | None,
    diff_format: str,
    allow_missing_baseline: bool,
) -> int:
    structured = as_json or diff_format == "json"
    has_snapshot_mode = any(
        value is not None for value in (write, check, diff, diff_ref)
    )
    if as_json and has_snapshot_mode:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message=(
                "--json cannot be combined with snapshot write, check, or diff modes."
            ),
            details=None,
            as_json=True,
            human_message=(
                "tenchi tools: --json cannot be combined with snapshot write, "
                "check, or diff modes"
            ),
        )
    if diff is None and diff_ref is None and diff_format != "text":
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--diff-format requires --diff or --diff-ref.",
            details=None,
            as_json=structured,
            human_message="tenchi tools: --diff-format requires --diff or --diff-ref",
        )
    if snapshot is not None and diff_ref is None:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--snapshot requires --diff-ref.",
            details=None,
            as_json=structured,
            human_message="tenchi tools: --snapshot requires --diff-ref",
        )

    if allow_missing_baseline and diff_ref is None:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--allow-missing-baseline requires --diff-ref.",
            details=None,
            as_json=structured,
            human_message="tenchi tools: --allow-missing-baseline requires --diff-ref",
        )

    try:
        with redirect_stdout(sys.stderr):
            group = load_tool_group(Path.cwd(), target)
            manifest = tool_manifest(group)
    except OperationError as exc:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message=str(exc)
            if isinstance(exc, MissingCapabilityError)
            else "Could not load the configured application-tool target.",
            details={"target": target, "next_step": exc.preview}
            if isinstance(exc, MissingCapabilityError)
            else {"target": target},
            as_json=structured,
            human_message=f"tenchi tools: {exc}",
        )

    rendered = render_tool_snapshot(manifest)
    if write is not None:
        try:
            Path(write).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            fail(f"tenchi tools: could not write snapshot {write!r}: {exc}")
            return 1
        print(f"Wrote {write}")
        return 0
    if check is not None:
        return _check_tool_snapshot(Path(check), rendered, manifest)
    if diff is not None:
        return _diff_tool_snapshot(
            Path(diff),
            manifest,
            output_format=diff_format,
        )
    if diff_ref is not None:
        return _diff_tool_ref(
            diff_ref,
            Path(snapshot or "tools.json"),
            manifest,
            output_format=diff_format,
            allow_missing_baseline=allow_missing_baseline,
        )
    if as_json:
        print_agent_json(
            "tool_list",
            tool_list_result(Path.cwd(), group).as_dict(),
        )
    else:
        sys.stdout.write(rendered)
    return 0


def _check_tool_snapshot(
    path: Path,
    rendered: str,
    current: ToolManifest,
) -> int:
    try:
        expected = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"tenchi tools: could not read snapshot {str(path)!r}: {exc}")
        fail(
            f"Rerun the same command with --write {path} instead of --check "
            "to create it."
        )
        return 1

    if expected == rendered:
        print(f"Tool snapshot matches {path}")
        return 0

    fail(f"tenchi tools: snapshot differs: {path}")
    try:
        result = compare_tool_baseline(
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

    diff = tool_snapshot_diff(expected, rendered, snapshot_path=str(path))
    if diff:
        print(file=sys.stderr)
        print(diff, file=sys.stderr, end="" if diff.endswith("\n") else "\n")
    print(file=sys.stderr)
    fail(
        f"Review compatibility with --diff {path} in place of --check. "
        f"Use --write {path} only after reviewing the changes."
    )
    return 1


def _diff_tool_snapshot(
    path: Path,
    current: ToolManifest,
    *,
    output_format: str,
) -> int:
    try:
        baseline_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_SNAPSHOT_READ_FAILED",
            message="Could not read the application-tool baseline.",
            details={"path": str(path)},
            as_json=output_format == "json",
            human_message=(
                f"tenchi tools: could not read baseline {str(path)!r}: {exc}"
            ),
        )
    return _compare_tool_baseline(
        baseline_text,
        baseline_label=str(path),
        current=current,
        output_format=output_format,
    )


def _diff_tool_ref(
    ref: str,
    snapshot: Path,
    current: ToolManifest,
    *,
    output_format: str,
    allow_missing_baseline: bool,
) -> int:
    try:
        baseline = read_git_snapshot(
            Path.cwd(),
            ref=ref,
            snapshot=snapshot,
            missing_text=(
                render_tool_snapshot(
                    {"schema_version": TOOL_MANIFEST_VERSION, "tools": []}
                )
                if allow_missing_baseline
                else None
            ),
        )
        baseline_text = baseline.text
        baseline_label = baseline.label
    except OperationError as exc:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not read the application-tool baseline from Git.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi tools: {exc}",
        )
    return _compare_tool_baseline(
        baseline_text,
        baseline_label=baseline_label,
        current=current,
        output_format=output_format,
        baseline_present=baseline.present,
    )


def _compare_tool_baseline(
    baseline_text: str,
    *,
    baseline_label: str,
    current: ToolManifest,
    output_format: str,
    baseline_present: bool = True,
) -> int:
    try:
        result = compare_tool_baseline(
            Path.cwd(),
            baseline_text=baseline_text,
            baseline_label=baseline_label,
            current=current,
            baseline_present=baseline_present,
        )
    except OperationError as exc:
        return render_operation_error(
            operation="tools",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not compare the application-tool baseline.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi tools: {exc}",
        )

    if output_format == "json":
        print_agent_json("tool_diff", result.as_dict())
    else:
        sys.stdout.write(
            render_tool_compatibility_report(
                result.report,
                baseline_path=baseline_label,
            )
        )
    return 0 if result.report.compatible else 1
