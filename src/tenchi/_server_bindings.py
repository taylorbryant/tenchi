"""Compile contract types and response definitions for HTTP dispatch."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from jsonschema.protocols import Validator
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
from ._media_types import is_json_media_type
from ._response_validation import response_schema_validator, validate_response_aliases
from .contracts import Contract
from .errors import ConfigurationError
from .responses import ResponseDef
from .routes import Route
from .webhooks import Webhook


@dataclass(frozen=True, slots=True)
class BoundRoute:
    route: Route
    params_adapter: TypeAdapter[Any] | None
    query_adapter: TypeAdapter[Any] | None
    headers_adapter: TypeAdapter[Any] | None
    request_adapter: TypeAdapter[Any] | None
    response_adapter: TypeAdapter[Any] | None
    response_validator: Validator | None
    response_headers_adapter: TypeAdapter[Any] | None
    response_header_names: frozenset[str]
    required_response_headers: frozenset[str]
    query_sequence_fields: frozenset[str]
    header_fields: tuple[str, ...]
    body_limit: int | None
    lifecycle_headers: tuple[tuple[str, str], ...]
    responses: tuple[_BoundResponse, ...]
    webhook: Webhook | None


@dataclass(frozen=True, slots=True)
class _BoundResponse:
    definition: ResponseDef[Any, Any]
    response_adapter: TypeAdapter[Any] | None
    response_validator: Validator | None
    response_headers_adapter: TypeAdapter[Any] | None
    response_header_names: frozenset[str]
    required_response_headers: frozenset[str]


def contract_adapter(
    contract: Contract[Any, Any], slot: str
) -> TypeAdapter[Any] | None:
    annotation = getattr(contract, slot)
    return _annotation_adapter(
        contract,
        annotation,
        slot=slot,
        label=f"route {contract.name!r}",
    )


def _annotation_adapter(
    contract: Contract[Any, Any],
    annotation: Any,
    *,
    slot: str,
    label: str,
) -> TypeAdapter[Any] | None:
    if annotation is None:
        return None
    type_name = getattr(annotation, "__name__", repr(annotation))
    try:
        adapter = TypeAdapter(annotation)
        if not adapter.pydantic_complete:
            adapter.rebuild(raise_errors=True)
        if not adapter.pydantic_complete:
            raise TypeError("adapter remains incomplete after rebuilding")
    except Exception as exc:
        raise ConfigurationError(
            f"create_app: {label} has a {slot} type {type_name} "
            f"Pydantic cannot validate: {exc}"
        ) from exc
    if slot == "response":
        validate_response_aliases(adapter, label=label)
    if slot in {"params", "query", "headers", "response_headers"}:
        mode = "serialization" if slot == "response_headers" else "validation"
        try:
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
                f"create_app: {label} has a {slot} type "
                f"{type_name} Pydantic cannot describe: {exc}"
            ) from exc
        if slot == "response_headers":
            _response_header_fields(
                schema,
                label=(f"create_app: {label} response_headers type {type_name}"),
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
                label=f"create_app: {label} {slot} type {type_name}",
                serialization_schema=serialization_schema,
            )
            if slot == "headers" and contract.idempotency_key:
                assert serialization_schema is not None
                _validate_idempotency_key_header(
                    schema,
                    label=f"create_app: {label} headers type {type_name}",
                    serialization_schema=serialization_schema,
                )
        elif _object_schema(schema) is None:
            raise ConfigurationError(
                f"create_app: {label} has a {slot} type "
                f"{type_name} that must describe object-shaped input"
            )
    return adapter


def bind_response(
    contract: Contract[Any, Any], definition: ResponseDef[Any, Any]
) -> _BoundResponse:
    label = f"route {contract.name!r} response status {definition.status}"
    response_adapter = _annotation_adapter(
        contract,
        definition.body,
        slot="response",
        label=label,
    )
    response_headers_adapter = _annotation_adapter(
        contract,
        definition.headers,
        slot="response_headers",
        label=label,
    )
    names, required = response_header_name_sets(
        contract,
        response_headers_adapter,
        label=label,
    )
    return _BoundResponse(
        definition=definition,
        response_adapter=response_adapter,
        response_validator=(
            response_schema_validator(response_adapter, label=label)
            if definition.media_type is not None
            and is_json_media_type(definition.media_type)
            and not definition.passthrough
            else None
        ),
        response_headers_adapter=response_headers_adapter,
        response_header_names=names,
        required_response_headers=required,
    )


def response_header_name_sets(
    contract: Contract[Any, Any],
    adapter: TypeAdapter[Any] | None,
    *,
    label: str | None = None,
) -> tuple[frozenset[str], frozenset[str]]:
    if adapter is None:
        return frozenset(), frozenset()
    fields = _response_header_fields(
        adapter.json_schema(mode="serialization", by_alias=True),
        label=f"create_app: {label or f'route {contract.name!r}'} response_headers",
    )
    names = frozenset(wire_name.casefold() for _, wire_name, _, _ in fields)
    required = frozenset(
        wire_name.casefold() for _, wire_name, _, is_required in fields if is_required
    )
    return names, required


def sequence_query_fields(adapter: TypeAdapter[Any] | None) -> frozenset[str]:
    """Wire names of query fields whose schemas expect repeated values."""
    if adapter is None:
        return frozenset()
    schema = adapter.json_schema(mode="validation", by_alias=True)
    return frozenset(
        name
        for name, field_schema in _request_parameter_fields(
            schema,
            location="query",
            label="query input",
        )
        if _query_parameter_is_sequence(schema, field_schema, seen_refs=set())
    )


def header_field_names(adapter: TypeAdapter[Any] | None) -> tuple[str, ...]:
    if adapter is None:
        return ()
    schema = _object_schema(adapter.json_schema(mode="validation", by_alias=True))
    if schema is None:
        return ()  # The adapter was already checked during composition.
    properties = schema.get("properties", {})
    if not isinstance(properties, Mapping):
        return ()
    return tuple(cast(Mapping[str, Any], properties))
