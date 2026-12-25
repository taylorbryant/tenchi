"""Client type preflight, adapter caching, and HTTP parameter round trips."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, cast

import httpx
from pydantic import TypeAdapter

from ._http_parameters import (
    query_parameter_is_sequence as _query_parameter_is_sequence,
)
from ._http_parameters import request_parameter_fields as _request_parameter_fields
from ._http_parameters import resolve_object_schema as _object_schema
from ._http_parameters import response_header_fields as _response_header_fields
from ._http_parameters import (
    validate_idempotency_key_header as _validate_idempotency_key_header,
)
from ._response_validation import validate_response_aliases
from ._values import same_python_value
from .contracts import Contract
from .errors import ConfigurationError
from .responses import ResponseDef

_adapters: dict[Any, TypeAdapter[Any]] = {}


@dataclass(frozen=True, slots=True)
class _ClientResponseDef:
    definition: ResponseDef[Any, Any]
    response_adapter: TypeAdapter[Any] | None
    response_headers_adapter: TypeAdapter[Any] | None


def encoded_query_input(
    adapter: TypeAdapter[Any], values: Mapping[str, Any]
) -> dict[str, str | list[str]]:
    schema = adapter.json_schema(mode="validation", by_alias=True)
    sequence_fields = frozenset(
        name
        for name, field_schema in _request_parameter_fields(
            schema,
            location="query",
            label="query input",
        )
        if _query_parameter_is_sequence(schema, field_schema, seen_refs=set())
    )
    encoded: dict[str, str | list[str]] = {}
    for key, value in httpx.QueryParams(values).multi_items():
        existing = encoded.get(key)
        if existing is None:
            encoded[key] = [value] if key in sequence_fields else value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            encoded[key] = [existing, value]
    return encoded


def encoded_header_input(
    adapter: TypeAdapter[Any], values: Mapping[str, str]
) -> dict[str, str]:
    schema = adapter.json_schema(mode="validation", by_alias=True)
    fields = _request_parameter_fields(
        schema,
        location="header",
        label="header input",
    )
    normalized = {name.casefold(): value for name, value in values.items()}
    return {
        name: normalized[wire_name]
        for name, _ in fields
        if (wire_name := name.replace("_", "-").casefold()) in normalized
    }


def render_request_header_value(name: str, value: object, *, label: str) -> str:
    rendered = str(value).lower() if isinstance(value, bool) else str(value)
    if "\r" in rendered or "\n" in rendered:
        raise ValueError(f"{label} field {name!r} must not contain CR or LF")
    if rendered[:1] in {" ", "\t"} or rendered[-1:] in {" ", "\t"}:
        raise ValueError(
            f"{label} field {name!r} must not start or end with whitespace"
        )
    if any(ord(character) < 32 or ord(character) == 127 for character in rendered):
        raise ValueError(f"{label} field {name!r} must not contain control characters")
    try:
        rendered.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{label} field {name!r} must be ASCII encodable") from exc
    return rendered


def serialized_parameter_values(
    adapter: TypeAdapter[Any],
    value: object,
    *,
    location: str,
    label: str,
) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigurationError(
            f"{label} serialization must produce an object with string field names"
        )
    mapping = cast(Mapping[object, object], value)
    if not all(isinstance(name, str) for name in mapping):
        raise ConfigurationError(
            f"{label} serialization must produce an object with string field names"
        )
    values = {cast(str, name): item for name, item in mapping.items()}
    schema = adapter.json_schema(mode="serialization", by_alias=True)
    declared = {
        name
        for name, _ in _request_parameter_fields(
            schema,
            location=location,
            label=label,
            check_required_nullable=False,
        )
    }
    if not set(values) <= declared:
        raise ConfigurationError(
            f"{label} serialization produced undeclared HTTP parameter fields"
        )
    return values


def validate_parameter_round_trip(
    adapter: TypeAdapter[Any],
    validated: Any,
    wire_input: Mapping[str, object],
    *,
    label: str,
) -> None:
    try:
        round_tripped = adapter.validate_python(wire_input)
    except Exception as exc:
        raise ConfigurationError(
            f"{label} serialization does not validate after HTTP encoding; "
            "request parameter serializers must round-trip"
        ) from exc
    if not same_python_value(validated, round_tripped):
        raise ConfigurationError(
            f"{label} serialization changes the validated value after HTTP "
            "encoding; request parameter serializers must round-trip"
        )


def parameter_serialization_copy(value: Any, *, label: str) -> Any:
    try:
        return deepcopy(value)
    except Exception as exc:
        raise ConfigurationError(
            f"{label} validated value cannot be isolated for safe serialization"
        ) from exc


def client_adapter(
    annotation: Any, *, contract: Contract[Any, Any], slot: str
) -> TypeAdapter[Any]:
    try:
        adapter = _adapters.get(annotation)
    except TypeError:  # unhashable annotation: skip the cache
        return _build_adapter(annotation, contract=contract, slot=slot)
    if adapter is None:
        adapter = _build_adapter(annotation, contract=contract, slot=slot)
        _adapters[annotation] = adapter
    return adapter


def preflight_contract_types(
    contract: Contract[Any, Any],
) -> tuple[
    TypeAdapter[Any] | None,
    TypeAdapter[Any] | None,
    tuple[_ClientResponseDef, ...],
]:
    """Build every declared adapter before a request can leave the process."""
    response_adapter: TypeAdapter[Any] | None = None
    response_headers_adapter: TypeAdapter[Any] | None = None
    slots = ["params", "query", "headers", "request"]
    if not contract.responses:
        slots.extend(("response", "response_headers"))
    for slot in slots:
        annotation = getattr(contract, slot)
        if annotation is None:
            continue
        adapter = client_adapter(annotation, contract=contract, slot=slot)
        if slot in {"params", "query", "headers", "response_headers"}:
            try:
                mode = "serialization" if slot == "response_headers" else "validation"
                schema = adapter.json_schema(mode=mode, by_alias=True)
                validation_schema = (
                    adapter.json_schema(mode="validation", by_alias=True)
                    if slot == "response_headers"
                    else None
                )
                serialization_schema = (
                    adapter.json_schema(mode="serialization", by_alias=True)
                    if slot in {"params", "query", "headers"}
                    else None
                )
            except Exception as exc:
                raise ConfigurationError(
                    f"{contract.name}: Pydantic cannot describe {slot} type "
                    f"{type_name(annotation)}: {exc}"
                ) from exc
            if slot == "response_headers":
                _response_header_fields(
                    schema,
                    label=(
                        f"{contract.name}: response_headers type "
                        f"{type_name(annotation)}"
                    ),
                    validation_schema=validation_schema,
                )
            elif slot in {"params", "query", "headers"}:
                _request_parameter_fields(
                    schema,
                    location={
                        "params": "path",
                        "query": "query",
                        "headers": "header",
                    }[slot],
                    label=(f"{contract.name}: {slot} type {type_name(annotation)}"),
                    serialization_schema=serialization_schema,
                )
                if slot == "headers" and contract.idempotency_key:
                    assert serialization_schema is not None
                    _validate_idempotency_key_header(
                        schema,
                        label=(
                            f"{contract.name}: headers type {type_name(annotation)}"
                        ),
                        serialization_schema=serialization_schema,
                    )
            elif _object_schema(schema) is None:
                raise ConfigurationError(
                    f"{contract.name}: {slot} type {type_name(annotation)} must "
                    "describe object-shaped input"
                )
        if slot == "response":
            validate_response_aliases(adapter, label=f"{contract.name}: response")
            response_adapter = adapter
        elif slot == "response_headers":
            response_headers_adapter = adapter
    responses: list[_ClientResponseDef] = []
    for definition in contract.responses:
        case_response_adapter = (
            client_adapter(definition.body, contract=contract, slot="response body")
            if definition.body is not None
            else None
        )
        case_headers_adapter = (
            client_adapter(
                definition.headers,
                contract=contract,
                slot="response headers",
            )
            if definition.headers is not None
            else None
        )
        if case_response_adapter is not None:
            validate_response_aliases(
                case_response_adapter,
                label=f"{contract.name}: response status {definition.status}",
            )
        if case_headers_adapter is not None:
            _response_header_fields(
                case_headers_adapter.json_schema(mode="serialization", by_alias=True),
                label=f"{contract.name}: response status {definition.status} headers",
                validation_schema=case_headers_adapter.json_schema(
                    mode="validation", by_alias=True
                ),
            )
        responses.append(
            _ClientResponseDef(
                definition=definition,
                response_adapter=case_response_adapter,
                response_headers_adapter=case_headers_adapter,
            )
        )
    return response_adapter, response_headers_adapter, tuple(responses)


def _build_adapter(
    annotation: Any, *, contract: Contract[Any, Any], slot: str
) -> TypeAdapter[Any]:
    try:
        adapter = TypeAdapter(annotation)
        if not adapter.pydantic_complete:
            adapter.rebuild(raise_errors=True)
        if not adapter.pydantic_complete:
            raise TypeError("adapter remains incomplete after rebuilding")
        return adapter
    except Exception as exc:
        type_name = getattr(annotation, "__name__", repr(annotation))
        raise ConfigurationError(
            f"{contract.name}: Pydantic cannot build an adapter for {slot} "
            f"type {type_name}: {exc}"
        ) from exc


def type_name(annotation: Any) -> str:
    return getattr(annotation, "__name__", repr(annotation))
