"""Compare validated job, tool, and evaluation manifests in stable name order."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from ._schema_compatibility import (
    ChangeSeverity,
    ChangeSink,
    JsonObject,
    as_object,
    compare_schema,
    field_changed,
)


def _indexed(
    document: JsonObject, collection: str, *, key: str = "name"
) -> dict[str, JsonObject]:
    return {
        cast(str, item[key]): item
        for value in cast(Sequence[object], document[collection])
        if (item := as_object(value))
    }


@dataclass(frozen=True, slots=True)
class ManifestComparator:
    changes: ChangeSink

    def compare(
        self,
        baseline: JsonObject,
        current: JsonObject,
        *,
        kind: Literal["job", "tool", "evaluation"],
    ) -> None:
        collection = f"{kind}s"
        if baseline["schema_version"] != current["schema_version"]:
            self.changes.add(
                "unknown", f"{kind} manifest", "manifest schema version changed"
            )
            return

        previous = _indexed(baseline, collection)
        updated = _indexed(current, collection)
        for name in sorted(updated.keys() - previous.keys()):
            self.changes.add("additive", f"{kind} {name!r}", f"{kind} added")
        for name in sorted(previous.keys() - updated.keys()):
            self.changes.add("breaking", f"{kind} {name!r}", f"{kind} removed")
        for name in sorted(previous.keys() & updated.keys()):
            before = previous[name]
            after = updated[name]
            location = f"{kind} {name!r}"
            if field_changed(before, after, "description"):
                self.changes.add("metadata", location, "description changed")
            if kind == "job":
                self._compare_job(before, after, location=location)
            elif kind == "tool":
                self._compare_tool(before, after, location=location)
            else:
                self._compare_evaluation(before, after, location=location)

        known = {"schema_version", collection}
        if any(
            field_changed(baseline, current, key)
            for key in (set(baseline) | set(current)) - known
        ):
            self.changes.add(
                "unknown", f"{kind} manifest", "unsupported manifest fields changed"
            )

    def _compare_input(
        self, before: JsonObject, after: JsonObject, *, location: str
    ) -> None:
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

    def _compare_job(
        self, before: JsonObject, after: JsonObject, *, location: str
    ) -> None:
        self._compare_input(before, after, location=location)
        known = {"name", "description", "input_schema"}
        if any(
            field_changed(before, after, key)
            for key in (set(before) | set(after)) - known
        ):
            self.changes.add("unknown", location, "unsupported job fields changed")

    def _compare_tool(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
        self._compare_input(before, after, location=location)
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
            _indexed(before, "errors", key="code"),
            _indexed(after, "errors", key="code"),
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

    def _compare_evaluation(
        self,
        before: JsonObject,
        after: JsonObject,
        *,
        location: str,
    ) -> None:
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
            _indexed(before, "metrics"),
            _indexed(after, "metrics"),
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
