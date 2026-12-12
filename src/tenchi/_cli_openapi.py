"""CLI commands for rendering, checking, and comparing OpenAPI snapshots."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, cast

from ._cli_operations import openapi_defaults
from ._cli_output import fail, print_agent_json, render_operation_error
from ._openapi_operations import (
    OperationError,
    compare_openapi_baseline,
    load_route_group,
    read_git_snapshot,
)
from .compatibility import render_compatibility_report
from .errors import ConfigurationError
from .openapi import openapi_schema
from .snapshots import (
    describe_openapi_drift,
    openapi_snapshot_diff,
    render_openapi_snapshot,
)


def run_openapi_command(
    target: str,
    title: str | None,
    version: str | None,
    *,
    description: str | None,
    security_json: str | None,
    write: str | None,
    check: str | None,
    diff: str | None,
    diff_ref: str | None,
    snapshot: str | None,
    diff_format: str,
) -> int:
    as_json = diff_format == "json"
    if diff is None and diff_ref is None and diff_format != "text":
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--diff-format requires --diff or --diff-ref.",
            details=None,
            as_json=as_json,
            human_message=(
                "tenchi openapi: --diff-format requires --diff or --diff-ref"
            ),
        )
    if snapshot is not None and diff_ref is None:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_INVALID_ARGUMENTS",
            message="--snapshot requires --diff-ref.",
            details=None,
            as_json=as_json,
            human_message="tenchi openapi: --snapshot requires --diff-ref",
        )

    root = Path.cwd()
    title, version, description, security_json = openapi_defaults(
        root,
        routes=target,
        title=title,
        version=version,
        description=description,
        security_json=security_json,
    )
    try:
        with redirect_stdout(sys.stderr):
            group = load_route_group(Path.cwd(), target)
    except OperationError as exc:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_TARGET_LOAD_FAILED",
            message="Could not load the configured OpenAPI route target.",
            details={"target": target},
            as_json=as_json,
            human_message=f"tenchi openapi: {exc}",
        )

    security: Mapping[str, Mapping[str, Any]] | None = None
    if security_json is not None:
        try:
            parsed_security: object = json.loads(security_json)
        except json.JSONDecodeError as exc:
            return render_operation_error(
                operation="openapi",
                code="TENCHI_CLI_INVALID_ARGUMENTS",
                message="--security must be valid JSON.",
                details={"line": exc.lineno, "column": exc.colno},
                as_json=as_json,
                human_message=(
                    "tenchi openapi: --security must be valid JSON "
                    f"(line {exc.lineno}, column {exc.colno})"
                ),
            )
        if not isinstance(parsed_security, Mapping):
            return render_operation_error(
                operation="openapi",
                code="TENCHI_CLI_INVALID_ARGUMENTS",
                message="--security must be a JSON object.",
                details=None,
                as_json=as_json,
                human_message="tenchi openapi: --security must be a JSON object",
            )
        security = cast(Mapping[str, Mapping[str, Any]], parsed_security)

    try:
        with redirect_stdout(sys.stderr):
            document = openapi_schema(
                group,
                title=title,
                version=version,
                description=description,
                security=security,
            )
    except ConfigurationError as exc:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_CONFIGURATION_INVALID",
            message="The OpenAPI configuration is invalid.",
            details=None,
            as_json=as_json,
            human_message=f"tenchi openapi: {exc}",
        )
    rendered = render_openapi_snapshot(document)
    if write is not None:
        try:
            Path(write).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            fail(f"tenchi openapi: could not write snapshot {write!r}: {exc}")
            return 1
        print(f"Wrote {write}")
        return 0
    if check is not None:
        return _check_openapi_snapshot(Path(check), rendered)
    if diff is not None:
        return _diff_openapi_snapshot(
            Path(diff),
            document,
            output_format=diff_format,
        )
    if diff_ref is not None:
        return _diff_openapi_ref(
            diff_ref,
            Path(snapshot or "openapi.json"),
            document,
            output_format=diff_format,
        )
    sys.stdout.write(rendered)
    return 0


def _check_openapi_snapshot(path: Path, rendered: str) -> int:
    try:
        expected = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        fail(f"tenchi openapi: could not read snapshot {str(path)!r}: {exc}")
        fail(
            f"Rerun the same command with --write {path} instead of --check "
            "to create it."
        )
        return 1

    if expected == rendered:
        print(f"OpenAPI snapshot matches {path}")
        return 0

    fail(f"tenchi openapi: snapshot differs: {path}")
    try:
        stored_document: object = json.loads(expected)
    except json.JSONDecodeError as exc:
        fail(
            "  - stored snapshot is not valid JSON "
            f"(line {exc.lineno}, column {exc.colno})"
        )
    else:
        generated_document: object = json.loads(rendered)
        for change in describe_openapi_drift(stored_document, generated_document):
            fail(f"  - {change}")

    diff = openapi_snapshot_diff(expected, rendered, snapshot_path=str(path))
    if diff:
        print(file=sys.stderr)
        print(diff, file=sys.stderr, end="" if diff.endswith("\n") else "\n")
    print(file=sys.stderr)
    fail(
        f"Run the same command with --write {path} instead of --check "
        "to accept this change."
    )
    return 1


def _diff_openapi_snapshot(
    path: Path,
    current: Mapping[str, object],
    *,
    output_format: str,
) -> int:
    try:
        baseline_text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_SNAPSHOT_READ_FAILED",
            message="Could not read the OpenAPI baseline.",
            details={"path": str(path)},
            as_json=output_format == "json",
            human_message=(
                f"tenchi openapi: could not read baseline {str(path)!r}: {exc}"
            ),
        )
    return _compare_openapi_baseline(
        baseline_text,
        baseline_label=str(path),
        current=current,
        output_format=output_format,
    )


def _diff_openapi_ref(
    ref: str,
    snapshot: Path,
    current: Mapping[str, object],
    *,
    output_format: str,
) -> int:
    try:
        baseline = read_git_snapshot(Path.cwd(), ref=ref, snapshot=snapshot)
        baseline_text = baseline.text
        baseline_label = baseline.label
    except OperationError as exc:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not read the OpenAPI baseline from Git.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi openapi: {exc}",
        )
    return _compare_openapi_baseline(
        baseline_text,
        baseline_label=baseline_label,
        current=current,
        output_format=output_format,
    )


def _compare_openapi_baseline(
    baseline_text: str,
    *,
    baseline_label: str,
    current: Mapping[str, object],
    output_format: str,
) -> int:
    try:
        result = compare_openapi_baseline(
            Path.cwd(),
            baseline_text=baseline_text,
            baseline_label=baseline_label,
            current=current,
        )
    except OperationError as exc:
        return render_operation_error(
            operation="openapi",
            code="TENCHI_CLI_OPERATION_FAILED",
            message="Could not compare the OpenAPI baseline.",
            details=None,
            as_json=output_format == "json",
            human_message=f"tenchi openapi: {exc}",
        )

    if output_format == "json":
        print_agent_json("openapi_diff", result.as_dict())
    else:
        sys.stdout.write(
            render_compatibility_report(result.report, baseline_path=baseline_label)
        )
    return 0 if result.report.compatible else 1
