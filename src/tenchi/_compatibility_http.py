"""Inspect OpenAPI operations, security, and documented error envelopes."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from ._http_parameters import schema_json_types as _schema_json_types
from ._http_parameters import (
    schema_requires_non_empty_string as _schema_requires_non_empty_string,
)
from ._schema_compatibility import JsonObject, as_object
from .errors import ERROR_SOURCE_HEADER as _ERROR_SOURCE_HEADER
from .errors import internal_server_error as _internal_server_error

type OperationKey = tuple[str, str]


HTTP_METHODS = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
)


def parameters(value: object) -> dict[tuple[str, str], JsonObject] | None:
    if value is None:
        return {}
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return None
    result: dict[tuple[str, str], JsonObject] = {}
    for item in cast(Sequence[object], value):
        parameter = as_object(item)
        name = parameter.get("name")
        location = parameter.get("in")
        if not isinstance(name, str) or not isinstance(location, str):
            return None
        key = (location, name)
        if key in result:
            return None
        result[key] = parameter
    return result


def has_idempotency_key_parameter(
    document: JsonObject,
    operation: JsonObject,
) -> bool:
    fields = parameters(operation.get("parameters"))
    if fields is None:
        return False
    matches = [
        parameter
        for (location, name), parameter in fields.items()
        if location == "header" and name.casefold() == "idempotency-key"
    ]
    if len(matches) != 1 or matches[0].get("required") is not True:
        return False
    schema = as_object(matches[0].get("schema"))
    return _schema_json_types(document, schema, seen_refs=set()) == frozenset(
        {"string"}
    ) and _schema_requires_non_empty_string(document, schema, seen_refs=set())


def effective_security(document: JsonObject, operation: JsonObject) -> object:
    return (
        operation.get("security")
        if "security" in operation
        else document.get("security")
    )


def is_public_security(value: object) -> bool:
    return value is None or value == []


def operations(document: JsonObject) -> dict[OperationKey, JsonObject]:
    operations: dict[OperationKey, JsonObject] = {}
    for path, path_item in as_object(document.get("paths")).items():
        for method, operation in as_object(path_item).items():
            if method in HTTP_METHODS:
                operations[(method, path)] = as_object(operation)
    return operations


def parameter_location(operation: str, key: tuple[str, str]) -> str:
    location, name = key
    return f"{operation} {location} parameter {name!r}"


def operation_label(method: str, path: str) -> str:
    return f"{method.upper()} {path}"


def operation_sort_key(key: OperationKey) -> tuple[str, str]:
    method, path = key
    return path, method


def documents_framework_internal_error(
    document: JsonObject,
    response: JsonObject,
) -> bool:
    headers = as_object(response.get("headers"))
    if set(response) != {"description", "content", "headers"}:
        return False
    if not isinstance(response.get("description"), str):
        return False
    if len(headers) != 1 or not any(
        name.casefold() == _ERROR_SOURCE_HEADER.casefold() for name in headers
    ):
        return False
    codes = tenchi_error_codes(document, response)
    sources = _tenchi_error_sources(response)
    return codes == frozenset({_internal_server_error.code}) and sources == frozenset(
        {"framework"}
    )


def tenchi_error_codes(
    document: JsonObject,
    response: JsonObject,
) -> frozenset[str] | None:
    schema = _application_json_schema(response)
    if schema is None:
        return None
    all_of = schema.get("allOf")
    if not isinstance(all_of, Sequence) or isinstance(all_of, str | bytes):
        return None
    parts = cast(Sequence[object], all_of)
    if len(parts) != 2:
        return None
    envelope = _resolved_schema(document, parts[0])
    restriction = as_object(parts[1])
    if set(schema) != {"allOf"} or not _is_tenchi_error_envelope(envelope):
        return None
    if set(restriction) != {"type", "properties"}:
        return None
    properties = as_object(restriction.get("properties"))
    if restriction.get("type") != "object" or set(properties) != {"code"}:
        return None
    code = as_object(properties.get("code"))
    if set(code) != {"type", "enum"} or code.get("type") != "string":
        return None
    raw_codes = code.get("enum")
    if not isinstance(raw_codes, Sequence) or isinstance(raw_codes, str | bytes):
        return None
    codes = cast(Sequence[object], raw_codes)
    if not codes or any(not isinstance(value, str) for value in codes):
        return None
    result = frozenset(cast(str, value) for value in codes)
    return result if len(result) == len(codes) else None


def _tenchi_error_sources(response: JsonObject) -> frozenset[str] | None:
    headers = as_object(response.get("headers"))
    matches = [
        as_object(value)
        for name, value in headers.items()
        if name.casefold() == _ERROR_SOURCE_HEADER.casefold()
    ]
    if len(matches) != 1:
        return None
    source = matches[0]
    if set(source) != {"description", "required", "schema"}:
        return None
    if not isinstance(source.get("description"), str):
        return None
    if source.get("required") is not True:
        return None
    schema = as_object(source.get("schema"))
    if set(schema) != {"type", "enum"} or schema.get("type") != "string":
        return None
    raw_sources = schema.get("enum")
    if not isinstance(raw_sources, Sequence) or isinstance(raw_sources, str | bytes):
        return None
    sources = cast(Sequence[object], raw_sources)
    if not sources or any(value not in {"app", "framework"} for value in sources):
        return None
    result = frozenset(cast(str, value) for value in sources)
    return result if len(result) == len(sources) else None


def is_legacy_tenchi_error(document: JsonObject, response: JsonObject) -> bool:
    schema = _application_json_schema(response)
    return schema is not None and _is_tenchi_error_envelope(
        _resolved_schema(document, schema)
    )


def _application_json_schema(response: JsonObject) -> JsonObject | None:
    content = as_object(response.get("content"))
    if set(content) != {"application/json"}:
        return None
    media = as_object(content.get("application/json"))
    if set(media) != {"schema"}:
        return None
    schema = media.get("schema")
    return as_object(cast(object, schema)) if isinstance(schema, Mapping) else None


def _resolved_schema(document: JsonObject, value: object) -> JsonObject:
    schema = as_object(value)
    reference = schema.get("$ref")
    prefix = "#/components/schemas/"
    if not isinstance(reference, str) or not reference.startswith(prefix):
        return schema
    # OpenAPI 3.1 permits siblings next to $ref. They are real constraints,
    # so this narrow recognizer must not discard them while deciding that a
    # response has Tenchi's exact generated shape.
    if set(schema) != {"$ref"}:
        return {}
    components = as_object(document.get("components"))
    schemas = as_object(components.get("schemas"))
    return as_object(schemas.get(reference.removeprefix(prefix)))


def _is_tenchi_error_envelope(schema: JsonObject) -> bool:
    properties = as_object(schema.get("properties"))
    code = as_object(properties.get("code"))
    message = as_object(properties.get("message"))
    details = as_object(properties.get("details"))
    request_id = as_object(properties.get("request_id"))
    required = schema.get("required")
    if not isinstance(required, Sequence) or isinstance(required, str | bytes):
        return False
    required_values = cast(Sequence[object], required)
    if any(not isinstance(value, str) for value in required_values):
        return False
    required_names = set(cast(Sequence[str], required_values))
    return (
        set(schema) == {"type", "title", "properties", "required"}
        and schema.get("type") == "object"
        and set(properties) == {"code", "message", "details", "request_id"}
        and code == {"type": "string"}
        and message == {"type": "string"}
        and details == {}
        and request_id == {"type": "string"}
        and len(required_names) == len(required_values)
        and required_names == {"code", "message"}
    )


def is_error_status(status: str) -> bool:
    return status == "default" or (status.isdigit() and int(status) >= 400)
