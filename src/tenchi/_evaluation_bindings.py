"""Validate evaluation case types, isolate inputs, and check callable signatures."""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Awaitable, Callable
from copy import deepcopy
from typing import Any, cast

from jsonschema import Draft202012Validator
from pydantic import TypeAdapter
from typing_extensions import TypeForm

from .errors import ConfigurationError


def build_case_type[CaseT](
    name: str,
    annotation: TypeForm[CaseT],
    *,
    error_type: type[Exception],
) -> tuple[TypeAdapter[CaseT], dict[str, object]]:
    """Compile the adapter and its canonical validation schema together."""
    try:
        adapter = cast(TypeAdapter[CaseT], TypeAdapter(cast(Any, annotation)))
        schema = adapter.json_schema(mode="validation", by_alias=True)
        canonical = cast(
            dict[str, object],
            json.loads(
                json.dumps(
                    schema,
                    allow_nan=False,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
            ),
        )
        Draft202012Validator.check_schema(canonical)
        return adapter, canonical
    except Exception as exc:
        raise error_type(
            f"evaluation({name!r}): Pydantic cannot use case type "
            f"{_type_name(annotation)}: {exc}"
        ) from exc


def validated_case_input[CaseT](
    evaluation_name: str,
    case_name: str,
    value: CaseT,
    adapter: TypeAdapter[CaseT],
    *,
    error_type: type[Exception],
) -> CaseT:
    isolated = _isolated_case_input(
        evaluation_name,
        case_name,
        value,
        error_type=error_type,
    )
    try:
        initially_validated = adapter.validate_python(isolated)
        representation = adapter.dump_python(
            initially_validated,
            mode="python",
            round_trip=True,
            warnings="error",
        )
        validated = adapter.validate_python(representation)
    except Exception as exc:
        raise error_type(
            f"evaluation({evaluation_name!r}): case {case_name!r} does not "
            "match the declared case type"
        ) from exc
    return _isolated_case_input(
        evaluation_name,
        case_name,
        validated,
        error_type=error_type,
    )


def _isolated_case_input[CaseT](
    evaluation_name: str,
    case_name: str,
    value: CaseT,
    *,
    error_type: type[Exception],
) -> CaseT:
    try:
        return deepcopy(value)
    except Exception as exc:
        raise error_type(
            f"evaluation({evaluation_name!r}): case {case_name!r} input "
            "cannot be isolated for evaluation"
        ) from exc


def validate_evaluator(
    name: str,
    case: object,
    evaluator: Callable[..., Awaitable[Any]],
    *,
    result_type: type[object],
    error_type: type[Exception],
) -> None:
    if not inspect.iscoroutinefunction(evaluator):
        raise error_type(
            f"evaluation({name!r}): evaluator {_describe(evaluator)} must be "
            "an async function"
        )
    try:
        signature = inspect.signature(evaluator)
    except (TypeError, ValueError) as exc:
        raise error_type(
            f"evaluation({name!r}): could not inspect evaluator "
            f"{_describe(evaluator)}: {exc}"
        ) from exc
    parameters = tuple(signature.parameters.values())
    if len(parameters) != 2:
        raise error_type(
            f"evaluation({name!r}): evaluator {_describe(evaluator)} must accept "
            "exactly 'case' and 'context'"
        )
    for expected, parameter in zip(("case", "context"), parameters, strict=True):
        if parameter.name != expected:
            raise error_type(
                f"evaluation({name!r}): evaluator {_describe(evaluator)} "
                f"parameter {parameter.name!r} must be named {expected!r}"
            )
        if parameter.kind not in (inspect.Parameter.POSITIONAL_OR_KEYWORD,):
            raise error_type(
                f"evaluation({name!r}): evaluator parameter {expected!r} must "
                "accept a positional argument"
            )
        if parameter.annotation is inspect.Parameter.empty:
            raise error_type(
                f"evaluation({name!r}): evaluator parameter {expected!r} must "
                "be annotated"
            )
    case_annotation = _resolved_annotation(
        name,
        evaluator,
        parameters[0].annotation,
        label="case",
        error_type=error_type,
    )
    if case_annotation != case:
        raise error_type(
            f"evaluation({name!r}): evaluator {_describe(evaluator)} case "
            f"annotation {_type_name(case_annotation)} does not match declared "
            f"case type {_type_name(case)}"
        )
    result_annotation = _resolved_annotation(
        name,
        evaluator,
        signature.return_annotation,
        label="return",
        error_type=error_type,
    )
    if result_annotation is not result_type:
        raise error_type(
            f"evaluation({name!r}): evaluator {_describe(evaluator)} return "
            f"annotation {_type_name(result_annotation)} must be "
            f"{result_type.__name__}"
        )


def _resolved_annotation(
    name: str,
    function: Callable[..., Any],
    annotation: object,
    *,
    label: str,
    error_type: type[Exception],
) -> object:
    if annotation is inspect.Signature.empty:
        raise error_type(
            f"evaluation({name!r}): evaluator {_describe(function)} {label} "
            "must be annotated"
        )
    candidate: Any = function
    while isinstance(candidate, functools.partial):
        candidate = candidate.func
    candidate = inspect.unwrap(candidate)
    namespace = getattr(candidate, "__globals__", {})
    original = annotation
    seen: set[str] = set()
    while isinstance(annotation, str):
        if annotation in seen:
            raise error_type(
                f"evaluation({name!r}): could not resolve {label} annotation "
                f"{original!r}: cyclic forward reference"
            )
        seen.add(annotation)
        try:
            annotation = eval(annotation, namespace)
        except Exception as exc:
            raise error_type(
                f"evaluation({name!r}): could not resolve {label} annotation "
                f"{original!r}: {exc}"
            ) from exc
    return annotation


def context_factory_takes_state(factory: Callable[..., Any]) -> bool:
    require_call_shape(
        factory,
        positional_arguments=(0, 1),
        label="create_evaluation_runner: context_factory",
        expectation="accept zero arguments, or one lifespan state argument",
    )
    try:
        signature = inspect.signature(factory)
    except (TypeError, ValueError) as exc:  # pragma: no cover - guarded above
        raise ConfigurationError(
            f"create_evaluation_runner: could not inspect context_factory: {exc}"
        ) from exc
    required = [
        parameter
        for parameter in signature.parameters.values()
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    return len(required) == 1


def require_call_shape(
    function: Callable[..., Any],
    *,
    positional_arguments: int | tuple[int, ...],
    label: str,
    expectation: str,
) -> None:
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{label} could not be inspected: {exc}") from exc
    counts = (
        (positional_arguments,)
        if isinstance(positional_arguments, int)
        else positional_arguments
    )
    for count in counts:
        try:
            signature.bind(*([object()] * count))
        except TypeError:
            continue
        return
    raise ConfigurationError(f"{label} must {expectation}")


def _describe(value: object) -> str:
    module = getattr(value, "__module__", None)
    name = getattr(value, "__qualname__", getattr(value, "__name__", None))
    if isinstance(module, str) and isinstance(name, str):
        return f"{module}.{name}"
    return repr(value)


def _type_name(value: object) -> str:
    return getattr(value, "__name__", repr(value))
