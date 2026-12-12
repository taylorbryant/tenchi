"""Validate the shape and policy of tool, job, and evaluation manifests."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from math import isfinite
from typing import cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from ._schema_compatibility import JsonObject, as_object
from .evaluations import MAX_EVALUATION_TOKENS

_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$")
_METRIC_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


def tool_manifest_document(value: object, *, label: str) -> JsonObject:
    document = as_object(value)
    if not document:
        raise ValueError(f"{label} must be a tool manifest object")
    version = document.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        raise ValueError(
            f"{label} tool manifest must contain a positive schema_version"
        )
    raw_tools = document.get("tools")
    if not isinstance(raw_tools, Sequence) or isinstance(raw_tools, str | bytes):
        raise ValueError(f"{label} tool manifest must contain a tools array")

    names: set[str] = set()
    for index, value in enumerate(cast(Sequence[object], raw_tools)):
        tool = as_object(value)
        name = tool.get("name")
        if not isinstance(name, str) or _TOOL_NAME.fullmatch(name) is None:
            raise ValueError(
                f"{label} tool manifest tools[{index}].name must use dotted snake_case"
            )
        if name in names:
            raise ValueError(f"{label} tool manifest repeats tool {name!r}")
        names.add(name)
        description = tool.get("description")
        if not isinstance(description, str) or not description.strip():
            raise ValueError(
                f"{label} tool manifest tool {name!r} must contain a "
                "non-empty description"
            )
        for field in ("input_schema", "output_schema", "annotations"):
            if not isinstance(tool.get(field), Mapping):
                raise ValueError(
                    f"{label} tool manifest tool {name!r} {field} must be an object"
                )
        for field in ("input_schema", "output_schema"):
            try:
                Draft202012Validator.check_schema(as_object(tool[field]))
            except SchemaError as exc:
                raise ValueError(
                    f"{label} tool manifest tool {name!r} {field} "
                    f"is not valid JSON Schema: {exc}"
                ) from exc
        _validate_tool_errors(tool, label=label, name=name)
        annotations = as_object(tool["annotations"])
        for annotation in (
            "read_only",
            "destructive",
            "idempotent",
            "open_world",
        ):
            if not isinstance(annotations.get(annotation), bool):
                raise ValueError(
                    f"{label} tool manifest tool {name!r} annotation "
                    f"{annotation!r} must be boolean"
                )
        if annotations["read_only"] is True and (
            annotations["destructive"] is True or annotations["idempotent"] is not True
        ):
            raise ValueError(
                f"{label} tool manifest tool {name!r} has inconsistent "
                "read-only safety annotations"
            )
    return document


def _validate_tool_errors(tool: JsonObject, *, label: str, name: str) -> None:
    raw_errors = tool.get("errors")
    if not isinstance(raw_errors, Sequence) or isinstance(raw_errors, str | bytes):
        raise ValueError(f"{label} tool manifest tool {name!r} errors must be an array")
    codes: set[str] = set()
    for index, value in enumerate(cast(Sequence[object], raw_errors)):
        error = as_object(value)
        code = error.get("code")
        message = error.get("message")
        if not isinstance(code, str) or not code or not isinstance(message, str):
            raise ValueError(
                f"{label} tool manifest tool {name!r} errors[{index}] "
                "must contain string code and message values"
            )
        if code in codes:
            raise ValueError(
                f"{label} tool manifest tool {name!r} repeats error {code!r}"
            )
        codes.add(code)


def job_manifest_document(value: object, *, label: str) -> JsonObject:
    document = as_object(value)
    if not document:
        raise ValueError(f"{label} must be a job manifest object")
    version = document.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        raise ValueError(f"{label} job manifest must contain a positive schema_version")
    raw_jobs = document.get("jobs")
    if not isinstance(raw_jobs, Sequence) or isinstance(raw_jobs, str | bytes):
        raise ValueError(f"{label} job manifest must contain a jobs array")

    names: set[str] = set()
    for index, value in enumerate(cast(Sequence[object], raw_jobs)):
        declared = as_object(value)
        required = {"name", "description", "input_schema"}
        missing = required - set(declared)
        if missing:
            fields = ", ".join(sorted(missing))
            raise ValueError(
                f"{label} job manifest jobs[{index}] is missing required fields: "
                f"{fields}"
            )
        name = declared.get("name")
        if not isinstance(name, str) or _TOOL_NAME.fullmatch(name) is None:
            raise ValueError(
                f"{label} job manifest jobs[{index}].name must use dotted snake_case"
            )
        if name in names:
            raise ValueError(f"{label} job manifest repeats job {name!r}")
        names.add(name)
        description = declared.get("description")
        if description is not None and (
            not isinstance(description, str) or not description.strip()
        ):
            raise ValueError(
                f"{label} job manifest job {name!r} description must be null "
                "or a non-empty string"
            )
        input_schema = declared.get("input_schema")
        if not isinstance(input_schema, Mapping):
            raise ValueError(
                f"{label} job manifest job {name!r} input_schema must be an object"
            )
        try:
            Draft202012Validator.check_schema(as_object(cast(object, input_schema)))
        except SchemaError as exc:
            raise ValueError(
                f"{label} job manifest job {name!r} input_schema is not valid "
                f"JSON Schema: {exc}"
            ) from exc
    return document


def evaluation_manifest_document(value: object, *, label: str) -> JsonObject:
    document = as_object(value)
    if not document:
        raise ValueError(f"{label} must be an evaluation manifest object")
    version = document.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version <= 0:
        raise ValueError(
            f"{label} evaluation manifest must contain a positive schema_version"
        )
    raw_evaluations = document.get("evaluations")
    if not isinstance(raw_evaluations, Sequence) or isinstance(
        raw_evaluations, str | bytes
    ):
        raise ValueError(
            f"{label} evaluation manifest must contain an evaluations array"
        )

    names: set[str] = set()
    for index, value in enumerate(cast(Sequence[object], raw_evaluations)):
        declared = as_object(value)
        required = {
            "name",
            "description",
            "kind",
            "case_schema",
            "cases",
            "metrics",
            "timeout_seconds",
            "max_tokens",
            "max_cost_usd",
        }
        missing = required - set(declared)
        if missing:
            fields = ", ".join(sorted(missing))
            raise ValueError(
                f"{label} evaluation manifest evaluations[{index}] is missing "
                f"required fields: {fields}"
            )
        name = declared.get("name")
        if not isinstance(name, str) or _TOOL_NAME.fullmatch(name) is None:
            raise ValueError(
                f"{label} evaluation manifest evaluations[{index}].name must "
                "use dotted snake_case"
            )
        if name in names:
            raise ValueError(f"{label} evaluation manifest repeats evaluation {name!r}")
        names.add(name)
        description = declared.get("description")
        if description is not None and (
            not isinstance(description, str) or not description.strip()
        ):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} description "
                "must be null or a non-empty string"
            )
        if declared.get("kind") not in ("deterministic", "model"):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} kind must be "
                "'deterministic' or 'model'"
            )
        case_schema = declared.get("case_schema")
        if not isinstance(case_schema, Mapping):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} case_schema "
                "must be an object"
            )
        try:
            Draft202012Validator.check_schema(as_object(cast(object, case_schema)))
        except SchemaError as exc:
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} case_schema "
                f"is not valid JSON Schema: {exc}"
            ) from exc
        _validate_evaluation_names(
            declared.get("cases"),
            label=label,
            evaluation=name,
        )
        _validate_evaluation_metrics(declared, label=label, name=name)
        _validate_positive_number(
            declared.get("timeout_seconds"),
            label=(f"{label} evaluation manifest evaluation {name!r} timeout_seconds"),
        )
        max_tokens = declared.get("max_tokens")
        if max_tokens is not None and (
            not isinstance(max_tokens, int)
            or isinstance(max_tokens, bool)
            or max_tokens <= 0
            or max_tokens > MAX_EVALUATION_TOKENS
        ):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} max_tokens "
                f"must be null or an integer from 1 to {MAX_EVALUATION_TOKENS}"
            )
        max_cost_usd = declared.get("max_cost_usd")
        if max_cost_usd is not None:
            _validate_positive_number(
                max_cost_usd,
                label=(f"{label} evaluation manifest evaluation {name!r} max_cost_usd"),
            )
    return document


def _validate_evaluation_names(
    value: object,
    *,
    label: str,
    evaluation: str,
) -> None:
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise ValueError(
            f"{label} evaluation manifest evaluation {evaluation!r} cases must "
            "be an array"
        )
    cases = cast(Sequence[object], value)
    if not cases:
        raise ValueError(
            f"{label} evaluation manifest evaluation {evaluation!r} must contain "
            "at least one case"
        )
    names: set[str] = set()
    for index, name in enumerate(cases):
        if not isinstance(name, str) or _TOOL_NAME.fullmatch(name) is None:
            raise ValueError(
                f"{label} evaluation manifest evaluation {evaluation!r} "
                f"cases[{index}] must use dotted snake_case"
            )
        if name in names:
            raise ValueError(
                f"{label} evaluation manifest evaluation {evaluation!r} repeats "
                f"case {name!r}"
            )
        names.add(name)


def _validate_evaluation_metrics(
    declared: JsonObject,
    *,
    label: str,
    name: str,
) -> None:
    value = declared.get("metrics")
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        raise ValueError(
            f"{label} evaluation manifest evaluation {name!r} metrics must be an array"
        )
    metrics = cast(Sequence[object], value)
    if not metrics:
        raise ValueError(
            f"{label} evaluation manifest evaluation {name!r} must contain "
            "at least one metric"
        )
    names: set[str] = set()
    for index, value in enumerate(metrics):
        metric = as_object(value)
        missing = {"name", "description", "threshold"} - set(metric)
        if missing:
            fields = ", ".join(sorted(missing))
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} "
                f"metrics[{index}] is missing required fields: {fields}"
            )
        metric_name = metric.get("name")
        if (
            not isinstance(metric_name, str)
            or _METRIC_NAME.fullmatch(metric_name) is None
        ):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} "
                f"metrics[{index}].name must use snake_case"
            )
        if metric_name in names:
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} repeats "
                f"metric {metric_name!r}"
            )
        names.add(metric_name)
        description = metric.get("description")
        if description is not None and (
            not isinstance(description, str) or not description.strip()
        ):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} metric "
                f"{metric_name!r} description must be null or a non-empty string"
            )
        threshold = metric.get("threshold")
        if (
            not isinstance(threshold, int | float)
            or isinstance(threshold, bool)
            or not _is_finite_number(threshold)
            or not 0 <= threshold <= 1
        ):
            raise ValueError(
                f"{label} evaluation manifest evaluation {name!r} metric "
                f"{metric_name!r} threshold must be a finite number from 0 to 1"
            )


def _validate_positive_number(value: object, *, label: str) -> None:
    if (
        not isinstance(value, int | float)
        or isinstance(value, bool)
        or not _is_finite_number(value)
        or value <= 0
    ):
        raise ValueError(f"{label} must be a finite number greater than zero")


def _is_finite_number(value: int | float) -> bool:
    try:
        return isfinite(value)
    except OverflowError:
        return False
