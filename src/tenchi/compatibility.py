"""Conservative compatibility analysis for Tenchi boundary documents.

The analyzer proves only a deliberately small set of changes safe. Anything
outside that set is reported as unknown so automation never mistakes
incomplete analysis for compatibility.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from ._compatibility_http import (
    HTTP_METHODS,
    documents_framework_internal_error,
    effective_security,
    has_idempotency_key_parameter,
    is_error_status,
    is_legacy_tenchi_error,
    is_public_security,
    operation_label,
    operation_sort_key,
    operations,
    parameter_location,
    parameters,
    tenchi_error_codes,
)
from ._manifest_validation import (
    evaluation_manifest_document,
    job_manifest_document,
    tool_manifest_document,
)
from ._schema_compatibility import (
    ChangeSeverity,
    Direction,
    JsonObject,
    as_object,
    compare_schema,
    field_changed,
)

type CompatibilityStatus = Literal["compatible", "incompatible", "review required"]

__all__ = [
    "CompatibilityChange",
    "CompatibilityReport",
    "analyze_evaluation_compatibility",
    "analyze_job_compatibility",
    "analyze_openapi_compatibility",
    "analyze_tool_compatibility",
    "render_compatibility_report",
    "render_evaluation_compatibility_report",
    "render_job_compatibility_report",
    "render_tool_compatibility_report",
]

_SEVERITIES: tuple[ChangeSeverity, ...] = (
    "breaking",
    "additive",
    "metadata",
    "unknown",
)
_ROOT_KNOWN = frozenset({"openapi", "info", "paths", "components", "security"})
_COMPONENTS_KNOWN = frozenset({"schemas", "securitySchemes"})
_OPERATION_METADATA = frozenset(
    {"summary", "description", "tags", "deprecated", "x-sunset"}
)
_OPERATION_KNOWN = frozenset(
    {
        "operationId",
        *_OPERATION_METADATA,
        "x-timeout-seconds",
        "x-tenchi-webhook",
        "x-tenchi-idempotency-key",
        "parameters",
        "requestBody",
        "responses",
        "security",
    }
)


@dataclass(frozen=True, slots=True)
class CompatibilityChange:
    """One classified difference between baseline and current documents."""

    severity: ChangeSeverity
    location: str
    message: str


@dataclass(frozen=True, slots=True)
class CompatibilityReport:
    """The complete, stable-order result of compatibility analysis."""

    changes: tuple[CompatibilityChange, ...]

    @property
    def compatible(self) -> bool:
        return not any(
            change.severity in ("breaking", "unknown") for change in self.changes
        )

    @property
    def status(self) -> CompatibilityStatus:
        if any(change.severity == "breaking" for change in self.changes):
            return "incompatible"
        if any(change.severity == "unknown" for change in self.changes):
            return "review required"
        return "compatible"

    def count(self, severity: ChangeSeverity) -> int:
        return sum(change.severity == severity for change in self.changes)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-serializable report with stable keys."""
        return {
            "status": self.status,
            "compatible": self.compatible,
            "counts": {severity: self.count(severity) for severity in _SEVERITIES},
            "changes": [
                {
                    "severity": change.severity,
                    "location": change.location,
                    "message": change.message,
                }
                for change in self.changes
            ],
        }


class _Collector:
    def __init__(self) -> None:
        self.values: list[CompatibilityChange] = []
        self._seen: set[tuple[str, str, str]] = set()

    def add(self, severity: ChangeSeverity, location: str, message: str) -> None:
        key = (severity, location, message)
        if key not in self._seen:
            self._seen.add(key)
            self.values.append(CompatibilityChange(severity, location, message))


class _Analyzer:
    def __init__(self, baseline: JsonObject, current: JsonObject) -> None:
        self.baseline = baseline
        self.current = current
        self.changes = _Collector()

    def run(self) -> CompatibilityReport:
        if field_changed(self.baseline, self.current, "info"):
            self.changes.add("metadata", "document", "API metadata changed")

        before_components = as_object(self.baseline.get("components"))
        after_components = as_object(self.current.get("components"))
        if field_changed(before_components, after_components, "securitySchemes"):
            self.changes.add(
                "unknown", "document security", "security scheme definitions changed"
            )
        self._unknown_fields(
            self.baseline,
            self.current,
            known=_ROOT_KNOWN,
            location="document",
            message="unsupported document fields changed",
        )
        self._unknown_fields(
            before_components,
            after_components,
            known=_COMPONENTS_KNOWN,
            location="document components",
            message="unsupported component fields changed",
        )
        self._compare_path_fields()

        before_operations = operations(self.baseline)
        after_operations = operations(self.current)
        before_keys = set(before_operations)
        after_keys = set(after_operations)
        for method, path in sorted(after_keys - before_keys, key=operation_sort_key):
            self.changes.add(
                "additive", operation_label(method, path), "operation added"
            )
        for method, path in sorted(before_keys - after_keys, key=operation_sort_key):
            self.changes.add(
                "breaking", operation_label(method, path), "operation removed"
            )
        for method, path in sorted(before_keys & after_keys, key=operation_sort_key):
            self._compare_operation(
                before_operations[(method, path)],
                after_operations[(method, path)],
                location=operation_label(method, path),
            )
        return CompatibilityReport(tuple(self.changes.values))

    def _compare_path_fields(self) -> None:
        before_paths = as_object(self.baseline.get("paths"))
        after_paths = as_object(self.current.get("paths"))
        for path in sorted(set(before_paths) | set(after_paths)):
            before = as_object(before_paths.get(path))
            after = as_object(after_paths.get(path))
            self._unknown_fields(
                before,
                after,
                known=HTTP_METHODS,
                location=f"path {path}",
                message="unsupported path fields changed",
            )

    def _compare_operation(
        self, before: JsonObject, after: JsonObject, *, location: str
    ) -> None:
        if field_changed(before, after, "operationId"):
            self.changes.add("breaking", location, "operation id changed")
        if any(field_changed(before, after, key) for key in _OPERATION_METADATA):
            self.changes.add("metadata", location, "operation metadata changed")
        if field_changed(before, after, "x-timeout-seconds"):
            self.changes.add("unknown", location, "request timeout changed")
        self._compare_webhook_requirement(before, after, location=location)
        self._compare_idempotency_guarantee(before, after, location=location)

        self._compare_security(
            effective_security(self.baseline, before),
            effective_security(self.current, after),
            location=location,
        )
        self._compare_parameters(
            before.get("parameters"), after.get("parameters"), location=location
        )
        self._compare_request_body(
            before.get("requestBody"), after.get("requestBody"), location=location
        )
        self._compare_responses(
            before.get("responses"), after.get("responses"), location=location
        )
        self._unknown_fields(
            before,
            after,
            known=_OPERATION_KNOWN,
            location=location,
            message="unsupported operation fields changed",
        )

    def _compare_webhook_requirement(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        if not field_changed(before, after, "x-tenchi-webhook"):
            return
        before_value = before.get("x-tenchi-webhook", False)
        after_value = after.get("x-tenchi-webhook", False)
        if not isinstance(before_value, bool) or not isinstance(after_value, bool):
            self.changes.add(
                "unknown",
                location,
                "webhook verification requirement changed",
            )
        elif not before_value and after_value:
            self.changes.add(
                "breaking",
                location,
                "webhook verification became required",
            )
        elif before_value and not after_value:
            self.changes.add(
                "additive",
                location,
                "webhook verification requirement was removed",
            )

    def _compare_idempotency_guarantee(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        field = "x-tenchi-idempotency-key"
        if not field_changed(before, after, field):
            return
        before_value = before.get(field)
        after_value = after.get(field)
        expected = "Idempotency-Key"
        before_valid = has_idempotency_key_parameter(self.baseline, before)
        after_valid = has_idempotency_key_parameter(self.current, after)
        if before_value is None and after_value == expected and after_valid:
            self.changes.add(
                "additive",
                location,
                "idempotency guarantee documented",
            )
        elif before_value == expected and after_value is None and before_valid:
            self.changes.add(
                "breaking",
                location,
                "idempotency guarantee removed",
            )
        else:
            self.changes.add(
                "unknown",
                location,
                "idempotency guarantee changed",
            )

    def _compare_security(
        self, before: object, after: object, *, location: str
    ) -> None:
        if before == after:
            return
        before_public = is_public_security(before)
        after_public = is_public_security(after)
        if before_public and after_public:
            return
        if before_public:
            self.changes.add("breaking", location, "authentication became required")
        elif after_public:
            self.changes.add(
                "additive", location, "authentication requirement was removed"
            )
        else:
            self.changes.add("unknown", location, "authentication requirements changed")

    def _compare_parameters(
        self, before_value: object, after_value: object, *, location: str
    ) -> None:
        before = parameters(before_value)
        after = parameters(after_value)
        if before is None or after is None:
            if before_value != after_value:
                self.changes.add(
                    "unknown", location, "unsupported parameter structure changed"
                )
            return

        before_keys = set(before)
        after_keys = set(after)
        for key in sorted(after_keys - before_keys):
            parameter = after[key]
            added_location = parameter_location(location, key)
            if parameter.get("required") is True:
                self.changes.add("breaking", added_location, "required parameter added")
            else:
                self.changes.add("additive", added_location, "optional parameter added")
        for key in sorted(before_keys - after_keys):
            self.changes.add(
                "breaking", parameter_location(location, key), "parameter removed"
            )
        for key in sorted(before_keys & after_keys):
            self._compare_parameter(before[key], after[key], location, key)

    def _compare_parameter(
        self,
        before: JsonObject,
        after: JsonObject,
        operation_location: str,
        key: tuple[str, str],
    ) -> None:
        location = parameter_location(operation_location, key)
        before_required = before.get("required") is True
        after_required = after.get("required") is True
        if not before_required and after_required:
            self.changes.add("breaking", location, "parameter became required")
        elif before_required and not after_required:
            self.changes.add("additive", location, "parameter became optional")
        self._schema(
            before.get("schema"),
            after.get("schema"),
            direction="input",
            location=location,
        )
        if any(
            field_changed(before, after, field)
            for field in ("description", "deprecated")
        ):
            self.changes.add("metadata", location, "parameter metadata changed")
        self._unknown_fields(
            before,
            after,
            known={"name", "in", "required", "schema", "description", "deprecated"},
            location=location,
            message="unsupported parameter fields changed",
        )

    def _compare_request_body(
        self, before_value: object, after_value: object, *, location: str
    ) -> None:
        before = as_object(before_value)
        after = as_object(after_value)
        body_location = f"{location} request body"
        if not before and not after:
            if before_value != after_value:
                self.changes.add("unknown", body_location, "request body shape changed")
            return
        if not before:
            severity: ChangeSeverity = (
                "breaking" if after.get("required") is True else "additive"
            )
            self.changes.add(severity, body_location, "request body added")
            return
        if not after:
            self.changes.add("breaking", body_location, "request body removed")
            return

        before_required = before.get("required") is True
        after_required = after.get("required") is True
        if not before_required and after_required:
            self.changes.add("breaking", body_location, "request body became required")
        elif before_required and not after_required:
            self.changes.add("additive", body_location, "request body became optional")
        self._compare_content(
            before.get("content"),
            after.get("content"),
            direction="input",
            location=body_location,
        )
        if field_changed(before, after, "description"):
            self.changes.add("metadata", body_location, "request body metadata changed")
        self._unknown_fields(
            before,
            after,
            known={"required", "content", "description"},
            location=body_location,
            message="unsupported request body fields changed",
        )

    def _compare_responses(
        self, before_value: object, after_value: object, *, location: str
    ) -> None:
        before = as_object(before_value)
        after = as_object(after_value)
        if not before or not after:
            if before_value != after_value:
                self.changes.add("breaking", location, "response set changed")
            return
        before_statuses = set(before)
        after_statuses = set(after)
        for status in sorted(after_statuses - before_statuses):
            response_location = f"{location} response {status}"
            if status == "500" and documents_framework_internal_error(
                self.current,
                as_object(after[status]),
            ):
                # Tenchi has always mapped unexpected and undeclared failures
                # to this response. Adding it to generated OpenAPI corrects
                # documentation rather than widening runtime behavior.
                self.changes.add(
                    "metadata",
                    response_location,
                    "framework error response documented",
                )
            else:
                self.changes.add("breaking", response_location, "response status added")
        for status in sorted(before_statuses - after_statuses):
            self.changes.add(
                "breaking", f"{location} response {status}", "response status removed"
            )
        for status in sorted(before_statuses & after_statuses):
            self._compare_response(
                as_object(before[status]),
                as_object(after[status]),
                location=f"{location} response {status}",
                error=is_error_status(status),
            )

    def _compare_response(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
        error: bool,
    ) -> None:
        has_exact_error_codes = error and (
            tenchi_error_codes(self.baseline, before) is not None
            and tenchi_error_codes(self.current, after) is not None
        )
        if field_changed(before, after, "description"):
            self.changes.add(
                "metadata" if not error or has_exact_error_codes else "breaking",
                location,
                (
                    "error description changed"
                    if has_exact_error_codes
                    else (
                        "error contract changed"
                        if error
                        else "response description changed"
                    )
                ),
            )
        compared_exact_error = error and self._compare_tenchi_error_content(
            before,
            after,
            location=location,
        )
        if not compared_exact_error:
            self._compare_content(
                before.get("content"),
                after.get("content"),
                direction="output",
                location=location,
            )
        self._compare_headers(
            before.get("headers"), after.get("headers"), location=location
        )
        self._unknown_fields(
            before,
            after,
            known={"description", "content", "headers"},
            location=location,
            message="unsupported response fields changed",
        )

    def _compare_tenchi_error_content(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> bool:
        before_codes = tenchi_error_codes(self.baseline, before)
        after_codes = tenchi_error_codes(self.current, after)
        before_legacy = is_legacy_tenchi_error(self.baseline, before)
        after_legacy = is_legacy_tenchi_error(self.current, after)

        if before_legacy and after_codes is not None:
            self.changes.add("additive", location, "error codes documented")
            return True
        if before_codes is not None and after_legacy:
            self.changes.add("breaking", location, "error codes became unconstrained")
            return True
        if before_codes is None or after_codes is None:
            return False

        for code in sorted(after_codes - before_codes):
            self.changes.add(
                "breaking",
                f"{location} error {code!r}",
                "error code added",
            )
        for code in sorted(before_codes - after_codes):
            self.changes.add(
                "additive",
                f"{location} error {code!r}",
                "error code removed",
            )
        return True

    def _compare_headers(
        self, before_value: object, after_value: object, *, location: str
    ) -> None:
        before = as_object(before_value)
        after = as_object(after_value)
        before_names = set(before)
        after_names = set(after)
        for name in sorted(after_names - before_names, key=str.casefold):
            self.changes.add(
                "additive", f"{location} header {name!r}", "response header added"
            )
        for name in sorted(before_names - after_names, key=str.casefold):
            self.changes.add(
                "breaking", f"{location} header {name!r}", "response header removed"
            )
        for name in sorted(before_names & after_names, key=str.casefold):
            self._compare_header(
                as_object(before[name]),
                as_object(after[name]),
                location=f"{location} header {name!r}",
            )

    def _compare_header(
        self, before: JsonObject, after: JsonObject, *, location: str
    ) -> None:
        before_required = before.get("required") is True
        after_required = after.get("required") is True
        if before_required and not after_required:
            self.changes.add("breaking", location, "response header became optional")
        elif not before_required and after_required:
            self.changes.add("additive", location, "response header became required")
        self._schema(
            before.get("schema"),
            after.get("schema"),
            direction="output",
            location=location,
        )
        if any(
            field_changed(before, after, field)
            for field in ("description", "deprecated")
        ):
            self.changes.add("metadata", location, "response header metadata changed")
        self._unknown_fields(
            before,
            after,
            known={"required", "schema", "description", "deprecated"},
            location=location,
            message="unsupported response header fields changed",
        )

    def _compare_content(
        self,
        before_value: object,
        after_value: object,
        *,
        direction: Direction,
        location: str,
    ) -> None:
        before = as_object(before_value)
        after = as_object(after_value)
        before_types = set(before)
        after_types = set(after)
        for media_type in sorted(after_types - before_types):
            severity: ChangeSeverity = (
                "additive" if direction == "input" else "breaking"
            )
            self.changes.add(severity, location, f"media type added: {media_type}")
        for media_type in sorted(before_types - after_types):
            self.changes.add("breaking", location, f"media type removed: {media_type}")
        for media_type in sorted(before_types & after_types):
            before_media = as_object(before[media_type])
            after_media = as_object(after[media_type])
            media_location = f"{location} {media_type}"
            self._schema(
                before_media.get("schema"),
                after_media.get("schema"),
                direction=direction,
                location=media_location,
            )
            if any(
                field_changed(before_media, after_media, field)
                for field in ("example", "examples")
            ):
                self.changes.add("metadata", media_location, "examples changed")
            self._unknown_fields(
                before_media,
                after_media,
                known={"schema", "example", "examples"},
                location=media_location,
                message="unsupported media fields changed",
            )

    def _schema(
        self,
        before: object,
        after: object,
        *,
        direction: Direction,
        location: str,
    ) -> None:
        compare_schema(
            before,
            after,
            direction=direction,
            baseline=self.baseline,
            current=self.current,
            location=location,
            changes=self.changes,
        )

    def _unknown_fields(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        known: set[str] | frozenset[str],
        location: str,
        message: str,
    ) -> None:
        unknown = (set(before) | set(after)) - known
        if any(field_changed(before, after, key) for key in unknown):
            self.changes.add("unknown", location, message)


def analyze_openapi_compatibility(
    baseline: object, current: object
) -> CompatibilityReport:
    """Classify changes from baseline to current conservatively.

    Both inputs must be OpenAPI 3.1 object documents. The supported dialect is
    the subset emitted by :func:`tenchi.openapi.openapi_schema`; changed
    constructs outside that subset are reported as unknown.
    """
    before = _document(baseline, label="baseline")
    after = _document(current, label="current")
    return _Analyzer(before, after).run()


class _ToolAnalyzer:
    def __init__(self, baseline: JsonObject, current: JsonObject) -> None:
        self.baseline = baseline
        self.current = current
        self.changes = _Collector()

    def run(self) -> CompatibilityReport:
        before_version = self.baseline["schema_version"]
        after_version = self.current["schema_version"]
        if before_version != after_version:
            self.changes.add(
                "unknown",
                "tool manifest",
                "manifest schema version changed",
            )
            return CompatibilityReport(tuple(self.changes.values))

        before_tools = _tools_by_name(self.baseline)
        after_tools = _tools_by_name(self.current)
        before_names = set(before_tools)
        after_names = set(after_tools)
        for name in sorted(after_names - before_names):
            self.changes.add("additive", f"tool {name!r}", "tool added")
        for name in sorted(before_names - after_names):
            self.changes.add("breaking", f"tool {name!r}", "tool removed")
        for name in sorted(before_names & after_names):
            self._compare_tool(
                before_tools[name],
                after_tools[name],
                location=f"tool {name!r}",
            )

        known = {"schema_version", "tools"}
        if any(
            field_changed(self.baseline, self.current, key)
            for key in (set(self.baseline) | set(self.current)) - known
        ):
            self.changes.add(
                "unknown",
                "tool manifest",
                "unsupported manifest fields changed",
            )
        return CompatibilityReport(tuple(self.changes.values))

    def _compare_tool(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        if field_changed(before, after, "description"):
            self.changes.add("metadata", location, "description changed")

        before_input = as_object(before["input_schema"])
        after_input = as_object(after["input_schema"])
        compare_schema(
            before_input,
            after_input,
            direction="input",
            baseline=before_input,
            current=after_input,
            location=f"{location} input",
            changes=self.changes,
        )
        before_output = as_object(before["output_schema"])
        after_output = as_object(after["output_schema"])
        compare_schema(
            before_output,
            after_output,
            direction="output",
            baseline=before_output,
            current=after_output,
            location=f"{location} output",
            changes=self.changes,
        )
        self._compare_errors(
            _tool_errors(before),
            _tool_errors(after),
            location=location,
        )
        self._compare_annotations(
            as_object(before["annotations"]),
            as_object(after["annotations"]),
            location=location,
        )

        known = {
            "name",
            "description",
            "input_schema",
            "output_schema",
            "errors",
            "annotations",
        }
        if any(
            field_changed(before, after, key)
            for key in (set(before) | set(after)) - known
        ):
            self.changes.add(
                "unknown",
                location,
                "unsupported tool fields changed",
            )

    def _compare_errors(
        self,
        before: dict[str, JsonObject],
        after: dict[str, JsonObject],
        *,
        location: str,
    ) -> None:
        before_codes = set(before)
        after_codes = set(after)
        for code in sorted(after_codes - before_codes):
            self.changes.add(
                "breaking",
                f"{location} error {code!r}",
                "application error added",
            )
        for code in sorted(before_codes - after_codes):
            self.changes.add(
                "additive",
                f"{location} error {code!r}",
                "application error removed",
            )
        for code in sorted(before_codes & after_codes):
            error_location = f"{location} error {code!r}"
            before_error = before[code]
            after_error = after[code]
            if field_changed(before_error, after_error, "message"):
                self.changes.add(
                    "metadata",
                    error_location,
                    "error message changed",
                )
            if any(
                field_changed(before_error, after_error, key)
                for key in (set(before_error) | set(after_error)) - {"code", "message"}
            ):
                self.changes.add(
                    "unknown",
                    error_location,
                    "unsupported error fields changed",
                )

    def _compare_annotations(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        safer_value = {
            "read_only": True,
            "destructive": False,
            "idempotent": True,
            "open_world": False,
        }
        for name, safe in safer_value.items():
            before_value = before[name]
            after_value = after[name]
            if before_value == after_value:
                continue
            severity: ChangeSeverity = "additive" if after_value == safe else "breaking"
            self.changes.add(
                severity,
                f"{location} annotation {name!r}",
                f"changed from {str(before_value).lower()} "
                f"to {str(after_value).lower()}",
            )
        known = set(safer_value)
        if any(
            field_changed(before, after, key)
            for key in (set(before) | set(after)) - known
        ):
            self.changes.add(
                "unknown",
                f"{location} annotations",
                "unsupported safety annotations changed",
            )


def analyze_tool_compatibility(
    baseline: object,
    current: object,
) -> CompatibilityReport:
    """Classify changes between versioned application-tool manifests.

    Input schemas are compared as values accepted by the current application;
    output schemas are compared as values existing consumers must continue to
    understand. Unsupported changes fail closed as unknown.
    """
    before = tool_manifest_document(baseline, label="baseline")
    after = tool_manifest_document(current, label="current")
    return _ToolAnalyzer(before, after).run()


class _JobAnalyzer:
    def __init__(self, baseline: JsonObject, current: JsonObject) -> None:
        self.baseline = baseline
        self.current = current
        self.changes = _Collector()

    def run(self) -> CompatibilityReport:
        if self.baseline["schema_version"] != self.current["schema_version"]:
            self.changes.add(
                "unknown",
                "job manifest",
                "manifest schema version changed",
            )
            return CompatibilityReport(tuple(self.changes.values))

        before_jobs = _jobs_by_name(self.baseline)
        after_jobs = _jobs_by_name(self.current)
        before_names = set(before_jobs)
        after_names = set(after_jobs)
        for name in sorted(after_names - before_names):
            self.changes.add("additive", f"job {name!r}", "job added")
        for name in sorted(before_names - after_names):
            self.changes.add("breaking", f"job {name!r}", "job removed")
        for name in sorted(before_names & after_names):
            before = before_jobs[name]
            after = after_jobs[name]
            location = f"job {name!r}"
            if field_changed(before, after, "description"):
                self.changes.add("metadata", location, "description changed")
            before_input = as_object(before["input_schema"])
            after_input = as_object(after["input_schema"])
            compare_schema(
                before_input,
                after_input,
                direction="input",
                baseline=before_input,
                current=after_input,
                location=f"{location} input",
                changes=self.changes,
            )
            known = {"name", "description", "input_schema"}
            if any(
                field_changed(before, after, key)
                for key in (set(before) | set(after)) - known
            ):
                self.changes.add(
                    "unknown",
                    location,
                    "unsupported job fields changed",
                )

        known = {"schema_version", "jobs"}
        if any(
            field_changed(self.baseline, self.current, key)
            for key in (set(self.baseline) | set(self.current)) - known
        ):
            self.changes.add(
                "unknown",
                "job manifest",
                "unsupported manifest fields changed",
            )
        return CompatibilityReport(tuple(self.changes.values))


def analyze_job_compatibility(
    baseline: object,
    current: object,
) -> CompatibilityReport:
    """Classify changes between versioned durable job-message manifests."""
    before = job_manifest_document(baseline, label="baseline")
    after = job_manifest_document(current, label="current")
    return _JobAnalyzer(before, after).run()


class _EvaluationAnalyzer:
    def __init__(self, baseline: JsonObject, current: JsonObject) -> None:
        self.baseline = baseline
        self.current = current
        self.changes = _Collector()

    def run(self) -> CompatibilityReport:
        if self.baseline["schema_version"] != self.current["schema_version"]:
            self.changes.add(
                "unknown",
                "evaluation manifest",
                "manifest schema version changed",
            )
            return CompatibilityReport(tuple(self.changes.values))

        before_items = _evaluations_by_name(self.baseline)
        after_items = _evaluations_by_name(self.current)
        before_names = set(before_items)
        after_names = set(after_items)
        for name in sorted(after_names - before_names):
            self.changes.add("additive", f"evaluation {name!r}", "evaluation added")
        for name in sorted(before_names - after_names):
            self.changes.add("breaking", f"evaluation {name!r}", "evaluation removed")
        for name in sorted(before_names & after_names):
            self._compare_evaluation(
                before_items[name],
                after_items[name],
                location=f"evaluation {name!r}",
            )

        known = {"schema_version", "evaluations"}
        if any(
            field_changed(self.baseline, self.current, key)
            for key in (set(self.baseline) | set(self.current)) - known
        ):
            self.changes.add(
                "unknown",
                "evaluation manifest",
                "unsupported manifest fields changed",
            )
        return CompatibilityReport(tuple(self.changes.values))

    def _compare_evaluation(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        if field_changed(before, after, "description"):
            self.changes.add("metadata", location, "description changed")

        before_kind = before["kind"]
        after_kind = after["kind"]
        if before_kind != after_kind:
            severity: ChangeSeverity = (
                "breaking" if after_kind == "model" else "additive"
            )
            self.changes.add(
                severity,
                location,
                f"kind changed from {before_kind!r} to {after_kind!r}",
            )

        self._compare_names(
            cast(Sequence[str], before["cases"]),
            cast(Sequence[str], after["cases"]),
            location=location,
            subject="case",
        )
        if before["case_schema"] != after["case_schema"]:
            self.changes.add(
                "unknown",
                f"{location} case schema",
                "case schema changed",
            )
        self._compare_metrics(
            _evaluation_metrics(before),
            _evaluation_metrics(after),
            location=location,
        )
        self._compare_limit(
            cast(float, before["timeout_seconds"]),
            cast(float, after["timeout_seconds"]),
            location=f"{location} timeout",
            subject="timeout",
            stricter_when="lower",
        )
        self._compare_optional_limit(
            cast(int | None, before["max_tokens"]),
            cast(int | None, after["max_tokens"]),
            location=f"{location} token budget",
            subject="token budget",
        )
        self._compare_optional_limit(
            cast(float | None, before["max_cost_usd"]),
            cast(float | None, after["max_cost_usd"]),
            location=f"{location} cost budget",
            subject="cost budget",
        )

        known = {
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
        if any(
            field_changed(before, after, key)
            for key in (set(before) | set(after)) - known
        ):
            self.changes.add("unknown", location, "unsupported fields changed")

    def _compare_names(
        self,
        before: Sequence[str],
        after: Sequence[str],
        *,
        location: str,
        subject: str,
    ) -> None:
        before_names = set(before)
        after_names = set(after)
        for name in sorted(after_names - before_names):
            self.changes.add(
                "additive",
                f"{location} {subject} {name!r}",
                f"{subject} added",
            )
        for name in sorted(before_names - after_names):
            self.changes.add(
                "breaking",
                f"{location} {subject} {name!r}",
                f"{subject} removed",
            )
        before_shared = [name for name in before if name in after_names]
        after_shared = [name for name in after if name in before_names]
        if before_shared != after_shared:
            self.changes.add(
                "unknown",
                f"{location} {subject} execution order",
                f"{subject} execution order changed",
            )

    def _compare_metrics(
        self,
        before: dict[str, JsonObject],
        after: dict[str, JsonObject],
        *,
        location: str,
    ) -> None:
        before_names = set(before)
        after_names = set(after)
        for name in sorted(after_names - before_names):
            self.changes.add(
                "additive",
                f"{location} metric {name!r}",
                "metric added",
            )
        for name in sorted(before_names - after_names):
            self.changes.add(
                "breaking",
                f"{location} metric {name!r}",
                "metric removed",
            )
        for name in sorted(before_names & after_names):
            metric_location = f"{location} metric {name!r}"
            before_metric = before[name]
            after_metric = after[name]
            if field_changed(before_metric, after_metric, "description"):
                self.changes.add(
                    "metadata",
                    metric_location,
                    "description changed",
                )
            self._compare_limit(
                cast(float, before_metric["threshold"]),
                cast(float, after_metric["threshold"]),
                location=f"{metric_location} threshold",
                subject="threshold",
                stricter_when="higher",
            )
            known = {"name", "description", "threshold"}
            if any(
                field_changed(before_metric, after_metric, key)
                for key in (set(before_metric) | set(after_metric)) - known
            ):
                self.changes.add(
                    "unknown",
                    metric_location,
                    "unsupported fields changed",
                )

    def _compare_limit(
        self,
        before: int | float,
        after: int | float,
        *,
        location: str,
        subject: str,
        stricter_when: Literal["higher", "lower"],
    ) -> None:
        if before == after:
            return
        stricter = after > before if stricter_when == "higher" else after < before
        severity: ChangeSeverity = "additive" if stricter else "breaking"
        self.changes.add(
            severity,
            location,
            f"{subject} {'increased' if after > before else 'decreased'} "
            f"from {before} to {after}",
        )

    def _compare_optional_limit(
        self,
        before: int | float | None,
        after: int | float | None,
        *,
        location: str,
        subject: str,
    ) -> None:
        if before == after:
            return
        if before is None:
            self.changes.add("additive", location, f"{subject} added")
            return
        if after is None:
            self.changes.add("breaking", location, f"{subject} removed")
            return
        self._compare_limit(
            before,
            after,
            location=location,
            subject=subject,
            stricter_when="lower",
        )


def analyze_evaluation_compatibility(
    baseline: object,
    current: object,
) -> CompatibilityReport:
    """Classify changes between payload-free evaluation policy manifests."""
    before = evaluation_manifest_document(baseline, label="baseline")
    after = evaluation_manifest_document(current, label="current")
    return _EvaluationAnalyzer(before, after).run()


def render_compatibility_report(
    report: CompatibilityReport, *, baseline_path: str
) -> str:
    """Render a concise human-readable compatibility report."""
    counts = ", ".join(
        f"{report.count(severity)} {severity}" for severity in _SEVERITIES
    )
    lines = [
        f"OpenAPI compatibility against {baseline_path}: {report.status}",
        counts,
    ]
    if not report.changes:
        lines.append("No API changes found.")
        return "\n".join(lines) + "\n"
    for severity in _SEVERITIES:
        group = [change for change in report.changes if change.severity == severity]
        if group:
            lines.extend(("", severity.upper()))
            lines.extend(f"  - {change.location}: {change.message}" for change in group)
    return "\n".join(lines) + "\n"


def render_tool_compatibility_report(
    report: CompatibilityReport,
    *,
    baseline_path: str,
) -> str:
    """Render a concise human-readable application-tool compatibility report."""
    counts = ", ".join(
        f"{report.count(severity)} {severity}" for severity in _SEVERITIES
    )
    lines = [
        f"Tool compatibility against {baseline_path}: {report.status}",
        counts,
    ]
    if not report.changes:
        lines.append("No tool changes found.")
        return "\n".join(lines) + "\n"
    for severity in _SEVERITIES:
        group = [change for change in report.changes if change.severity == severity]
        if group:
            lines.extend(("", severity.upper()))
            lines.extend(f"  - {change.location}: {change.message}" for change in group)
    return "\n".join(lines) + "\n"


def render_job_compatibility_report(
    report: CompatibilityReport,
    *,
    baseline_path: str,
) -> str:
    """Render a concise human-readable job-message compatibility report."""
    counts = ", ".join(
        f"{report.count(severity)} {severity}" for severity in _SEVERITIES
    )
    lines = [
        f"Job compatibility against {baseline_path}: {report.status}",
        counts,
    ]
    if not report.changes:
        lines.append("No job message changes found.")
        return "\n".join(lines) + "\n"
    for severity in _SEVERITIES:
        group = [change for change in report.changes if change.severity == severity]
        if group:
            lines.extend(("", severity.upper()))
            lines.extend(f"  - {change.location}: {change.message}" for change in group)
    return "\n".join(lines) + "\n"


def render_evaluation_compatibility_report(
    report: CompatibilityReport,
    *,
    baseline_path: str,
) -> str:
    """Render a concise human-readable evaluation-policy report."""
    counts = ", ".join(
        f"{report.count(severity)} {severity}" for severity in _SEVERITIES
    )
    lines = [
        f"Evaluation compatibility against {baseline_path}: {report.status}",
        counts,
    ]
    if not report.changes:
        lines.append("No evaluation policy changes found.")
        return "\n".join(lines) + "\n"
    for severity in _SEVERITIES:
        group = [change for change in report.changes if change.severity == severity]
        if group:
            lines.extend(("", severity.upper()))
            lines.extend(f"  - {change.location}: {change.message}" for change in group)
    return "\n".join(lines) + "\n"


def _document(value: object, *, label: str) -> JsonObject:
    document = as_object(value)
    if not document:
        raise ValueError(f"{label} must be an OpenAPI object document")
    if document.get("openapi") != "3.1.0":
        raise ValueError(f"{label} must be an OpenAPI 3.1.0 document")
    if not isinstance(document.get("info"), Mapping):
        raise ValueError(f"{label} OpenAPI document must contain an info object")
    paths = document.get("paths")
    if not isinstance(paths, Mapping):
        raise ValueError(f"{label} OpenAPI document must contain a paths object")
    components = document.get("components")
    if components is not None and not isinstance(components, Mapping):
        raise ValueError(f"{label} OpenAPI components must be an object")
    component_map = as_object(cast(object, components))
    for key in ("schemas", "securitySchemes"):
        if key in component_map and not isinstance(component_map[key], Mapping):
            raise ValueError(f"{label} OpenAPI components.{key} must be an object")
    for path, path_item_value in as_object(cast(object, paths)).items():
        if not isinstance(path_item_value, Mapping):
            raise ValueError(f"{label} OpenAPI path {path!r} must be an object")
        path_item = as_object(cast(object, path_item_value))
        for method in HTTP_METHODS & set(path_item):
            if not isinstance(path_item[method], Mapping):
                raise ValueError(
                    f"{label} OpenAPI operation {method.upper()} {path} "
                    "must be an object"
                )
    return document


def _evaluations_by_name(document: JsonObject) -> dict[str, JsonObject]:
    return {
        cast(str, declared["name"]): declared
        for value in cast(Sequence[object], document["evaluations"])
        if (declared := as_object(value))
    }


def _evaluation_metrics(declared: JsonObject) -> dict[str, JsonObject]:
    return {
        cast(str, metric["name"]): metric
        for value in cast(Sequence[object], declared["metrics"])
        if (metric := as_object(value))
    }


def _tools_by_name(document: JsonObject) -> dict[str, JsonObject]:
    return {
        cast(str, tool["name"]): tool
        for value in cast(Sequence[object], document["tools"])
        if (tool := as_object(value))
    }


def _jobs_by_name(document: JsonObject) -> dict[str, JsonObject]:
    return {
        cast(str, job["name"]): job
        for value in cast(Sequence[object], document["jobs"])
        if (job := as_object(value))
    }


def _tool_errors(tool: JsonObject) -> dict[str, JsonObject]:
    return {
        cast(str, error["code"]): error
        for value in cast(Sequence[object], tool["errors"])
        if (error := as_object(value))
    }
