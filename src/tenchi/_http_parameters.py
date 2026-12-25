"""Shared HTTP parameter schemas, wire names, and scalar header rendering."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, cast

from .errors import ConfigurationError

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
PATH_PARAMETER = re.compile(
    r"\{([a-zA-Z_][a-zA-Z0-9_]*)(?::([a-zA-Z_][a-zA-Z0-9_]*))?\}"
)
_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
_RESERVED_RESPONSE_HEADERS = frozenset(
    {
        "connection",
        "content-length",
        "content-type",
        "deprecation",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "set-cookie",
        "sunset",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "x-request-id",
        "x-tenchi-error-source",
    }
)
_RESERVED_REQUEST_HEADERS = frozenset(
    {
        "connection",
        "content-length",
        "content-type",
        "host",
        "keep-alive",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
_SCALAR_HEADER_TYPES = frozenset({"string", "integer", "number", "boolean", "null"})


def resolve_object_schema(
    schema: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Resolve a local root reference and return an object-shaped schema."""
    root = schema
    current = schema
    seen: set[str] = set()
    while True:
        if current.get("type") == "object" or "properties" in current:
            return current
        reference = current.get("$ref")
        if not isinstance(reference, str) or not reference.startswith("#/"):
            return None
        if reference in seen:
            return None
        seen.add(reference)
        target = _local_schema_reference(root, reference)
        if target is None:
            return None
        current = target


def response_header_fields(
    schema: Mapping[str, Any],
    *,
    label: str,
    reference_root: Mapping[str, Any] | None = None,
    validation_schema: Mapping[str, Any] | None = None,
) -> tuple[tuple[str, str, Mapping[str, Any], bool], ...]:
    """Validate and return single-valued response-header field metadata."""
    object_schema = resolve_object_schema(schema)
    if object_schema is None:
        raise ConfigurationError(f"{label} must describe object-shaped headers")
    if (
        "additionalProperties" in object_schema
        and object_schema["additionalProperties"] is not False
    ):
        raise ConfigurationError(
            f"{label} must declare fixed header fields; additional properties "
            "are not supported"
        )
    properties = object_schema.get("properties", {})
    if not isinstance(properties, Mapping):
        raise ConfigurationError(f"{label} must describe object-shaped headers")
    if validation_schema is not None:
        validation_object = resolve_object_schema(validation_schema)
        if (
            validation_object is not None
            and "additionalProperties" in validation_object
            and validation_object["additionalProperties"] is not False
        ):
            raise ConfigurationError(
                f"{label} must declare fixed header fields; additional properties "
                "are not supported"
            )
        validation_properties = (
            validation_object.get("properties")
            if validation_object is not None
            else None
        )
        if not isinstance(validation_properties, Mapping) or set(
            cast(Mapping[object, object], validation_properties)
        ) != set(cast(Mapping[object, object], properties)):
            raise ConfigurationError(
                f"{label} must use the same field names for validation and "
                "serialization; use Field(alias=...) for wire names and avoid "
                "computed response-header fields"
            )
    raw_required = object_schema.get("required", [])
    required: set[object] = (
        set(cast(list[object], raw_required))
        if isinstance(raw_required, list)
        else set()
    )
    fields: list[tuple[str, str, Mapping[str, Any], bool]] = []
    seen: set[str] = set()
    for raw_name, raw_schema in cast(Mapping[object, object], properties).items():
        if not isinstance(raw_name, str) or not isinstance(raw_schema, Mapping):
            raise ConfigurationError(f"{label} has an invalid header field")
        wire_name = raw_name.replace("_", "-")
        normalized = wire_name.casefold()
        if _HEADER_NAME.fullmatch(wire_name) is None:
            raise ConfigurationError(
                f"{label} header {wire_name!r} is not a valid HTTP header name"
            )
        if normalized in _RESERVED_RESPONSE_HEADERS:
            raise ConfigurationError(
                f"{label} header {wire_name!r} is reserved by the Tenchi framework"
            )
        if normalized in seen:
            raise ConfigurationError(
                f"{label} declares header {wire_name!r} more than once"
            )
        property_schema = cast(Mapping[str, Any], raw_schema)
        shapes = _parameter_schema_shapes(
            reference_root or schema,
            property_schema,
            seen_refs=set(),
        )
        if shapes is None or not shapes or not shapes <= {"scalar", "null"}:
            raise ConfigurationError(
                f"{label} header {wire_name!r} must be single-valued and scalar"
            )
        if raw_name in required and "null" in shapes:
            raise ConfigurationError(
                f"{label} header {wire_name!r} is required but accepts null, "
                "which cannot be represented as an HTTP response header"
            )
        seen.add(normalized)
        fields.append((raw_name, wire_name, property_schema, raw_name in required))
    return tuple(fields)


def request_parameter_fields(
    schema: Mapping[str, Any],
    *,
    location: str,
    label: str,
    serialization_schema: Mapping[str, Any] | None = None,
    check_required_nullable: bool = True,
) -> tuple[tuple[str, Mapping[str, Any]], ...]:
    """Validate fields that Tenchi can encode as HTTP parameters."""
    if location not in {"path", "query", "header"}:
        raise AssertionError(f"unsupported request parameter location {location!r}")
    fields = _request_parameter_fields_in_schema(
        schema,
        location=location,
        label=label,
        check_required_nullable=check_required_nullable,
    )
    if serialization_schema is not None:
        serialized_fields = _request_parameter_fields_in_schema(
            serialization_schema,
            location=location,
            label=label,
            check_required_nullable=False,
        )
        serialized_by_name = {
            _request_parameter_wire_name(location, name): field_schema
            for name, field_schema in serialized_fields
        }
        if {_request_parameter_wire_name(location, name) for name, _ in fields} != set(
            serialized_by_name
        ):
            raise ConfigurationError(
                f"{label} must use the same wire field names for validation and "
                "serialization; use Field(alias=...) for wire names and avoid "
                "computed parameter fields"
            )
        for name, field_schema in fields:
            validation_shapes = _parameter_schema_shapes(
                schema,
                field_schema,
                seen_refs=set(),
            )
            serialization_shapes = _parameter_schema_shapes(
                serialization_schema,
                serialized_by_name[_request_parameter_wire_name(location, name)],
                seen_refs=set(),
            )
            if (
                validation_shapes is None
                or serialization_shapes is None
                or validation_shapes - {"null"} != serialization_shapes - {"null"}
            ):
                raise ConfigurationError(
                    f"{label} field {name!r} must use the same scalar or array "
                    "shape for validation and serialization"
                )
    return fields


def validate_idempotency_key_header(
    schema: Mapping[str, Any],
    *,
    label: str,
    serialization_schema: Mapping[str, Any] | None = None,
) -> None:
    """Require the conventional idempotency header in both schema modes."""
    fields = request_parameter_fields(
        schema,
        location="header",
        label=label,
        serialization_schema=serialization_schema,
    )
    object_schema = resolve_object_schema(schema)
    required_value: object = object_schema.get("required", []) if object_schema else []
    required: set[object] = (
        set(cast(list[object], required_value))
        if isinstance(required_value, list)
        else set()
    )
    matching = next(
        (
            (name, field_schema)
            for name, field_schema in fields
            if _request_parameter_wire_name("header", name)
            == IDEMPOTENCY_KEY_HEADER.casefold()
        ),
        None,
    )
    valid = (
        matching is not None
        and matching[0] in required
        and schema_json_types(schema, matching[1], seen_refs=set())
        == frozenset({"string"})
        and schema_requires_non_empty_string(schema, matching[1], seen_refs=set())
    )
    if valid and serialization_schema is not None:
        serialized_fields = request_parameter_fields(
            serialization_schema,
            location="header",
            label=label,
            check_required_nullable=False,
        )
        serialized = next(
            (
                field_schema
                for name, field_schema in serialized_fields
                if _request_parameter_wire_name("header", name)
                == IDEMPOTENCY_KEY_HEADER.casefold()
            ),
            None,
        )
        valid = (
            serialized is not None
            and schema_json_types(
                serialization_schema,
                serialized,
                seen_refs=set(),
            )
            == frozenset({"string"})
            and schema_requires_non_empty_string(
                serialization_schema,
                serialized,
                seen_refs=set(),
            )
        )
    if not valid:
        raise ConfigurationError(
            f"{label} must declare one required, non-empty string field named "
            f"{IDEMPOTENCY_KEY_HEADER!r}"
        )


def schema_json_types(
    root: Mapping[str, Any],
    schema: Mapping[str, Any],
    *,
    seen_refs: set[str],
) -> frozenset[str] | None:
    reference = schema.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/"):
        if reference in seen_refs:
            return None
        target = _local_schema_reference(root, reference)
        return (
            schema_json_types(
                root,
                target,
                seen_refs={*seen_refs, reference},
            )
            if target is not None
            else None
        )
    for union_key in ("anyOf", "oneOf"):
        choices = schema.get(union_key)
        if not isinstance(choices, list) or not choices:
            continue
        types: set[str] = set()
        for choice in cast(list[object], choices):
            if not isinstance(choice, Mapping):
                return None
            choice_types = schema_json_types(
                root,
                cast(Mapping[str, Any], choice),
                seen_refs=set(seen_refs),
            )
            if choice_types is None:
                return None
            types.update(choice_types)
        return frozenset(types)
    intersections = schema.get("allOf")
    if isinstance(intersections, list) and intersections:
        known: list[frozenset[str]] = []
        for choice in cast(list[object], intersections):
            if not isinstance(choice, Mapping):
                return None
            choice_types = schema_json_types(
                root,
                cast(Mapping[str, Any], choice),
                seen_refs=set(seen_refs),
            )
            if choice_types is not None:
                known.append(choice_types)
        if not known:
            return None
        result = set(known[0])
        for choice_types in known[1:]:
            result.intersection_update(choice_types)
        return frozenset(result)

    schema_type = schema.get("type")
    if isinstance(schema_type, str):
        return frozenset({schema_type})
    if isinstance(schema_type, list) and all(
        isinstance(item, str) for item in cast(list[object], schema_type)
    ):
        return frozenset(cast(list[str], schema_type))
    if "const" in schema:
        return frozenset({_json_value_type(schema["const"])})
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        return frozenset(_json_value_type(value) for value in cast(list[object], enum))
    return None


def schema_has_uuid_format(root: Mapping[str, Any], schema: Mapping[str, Any]) -> bool:
    """Follow named parameter aliases, including aliases inside unions."""
    pending = [schema]
    seen_refs: set[str] = set()
    while pending:
        branch = pending.pop()
        reference = branch.get("$ref")
        if isinstance(reference, str):
            if reference.startswith("#/") and reference not in seen_refs:
                seen_refs.add(reference)
                target = _local_schema_reference(root, reference)
                if target is not None:
                    pending.append(target)
            continue
        format_name = branch.get("format")
        if isinstance(format_name, str) and format_name.startswith("uuid"):
            return True
        for key in ("anyOf", "oneOf"):
            choices = branch.get(key)
            if isinstance(choices, list):
                pending.extend(
                    cast(Mapping[str, Any], choice)
                    for choice in cast(list[object], choices)
                    if isinstance(choice, Mapping)
                )
    return False


def schema_requires_non_empty_string(
    root: Mapping[str, Any],
    schema: Mapping[str, Any],
    *,
    seen_refs: set[str],
) -> bool:
    if _schema_directly_requires_non_empty_string(schema):
        return True
    reference = schema.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/"):
        if reference in seen_refs:
            return False
        target = _local_schema_reference(root, reference)
        if target is None:
            return False
        if schema_requires_non_empty_string(
            root,
            target,
            seen_refs={*seen_refs, reference},
        ):
            return True
    for union_key in ("anyOf", "oneOf"):
        choices = schema.get(union_key)
        if isinstance(choices, list) and choices:
            return all(
                isinstance(choice, Mapping)
                and schema_requires_non_empty_string(
                    root,
                    cast(Mapping[str, Any], choice),
                    seen_refs=set(seen_refs),
                )
                for choice in cast(list[object], choices)
            )
    intersections = schema.get("allOf")
    if isinstance(intersections, list) and intersections:
        return any(
            isinstance(choice, Mapping)
            and schema_requires_non_empty_string(
                root,
                cast(Mapping[str, Any], choice),
                seen_refs=set(seen_refs),
            )
            for choice in cast(list[object], intersections)
        )
    return False


def _schema_directly_requires_non_empty_string(schema: Mapping[str, Any]) -> bool:
    minimum = schema.get("minLength")
    if isinstance(minimum, int) and not isinstance(minimum, bool) and minimum >= 1:
        return True
    constant = schema.get("const")
    if isinstance(constant, str):
        return bool(constant)
    enum = schema.get("enum")
    enum_values = cast(list[object], enum) if isinstance(enum, list) else []
    return bool(enum_values) and all(
        isinstance(value, str) and bool(value) for value in enum_values
    )


def _json_value_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, Mapping):
        return "object"
    return "unknown"


def _request_parameter_fields_in_schema(
    schema: Mapping[str, Any],
    *,
    location: str,
    label: str,
    check_required_nullable: bool = True,
) -> tuple[tuple[str, Mapping[str, Any]], ...]:
    object_schema = resolve_object_schema(schema)
    if object_schema is None:
        raise ConfigurationError(f"{label} must describe object-shaped input")
    if (
        "additionalProperties" in object_schema
        and object_schema["additionalProperties"] is not False
    ):
        raise ConfigurationError(
            f"{label} must declare fixed {location} fields; additional properties "
            "are not supported"
        )
    properties = object_schema.get("properties", {})
    if not isinstance(properties, Mapping):
        raise ConfigurationError(f"{label} must describe object-shaped input")
    raw_required = object_schema.get("required", [])
    required: set[object] = (
        set(cast(list[object], raw_required))
        if isinstance(raw_required, list)
        else set()
    )

    fields: list[tuple[str, Mapping[str, Any]]] = []
    header_names: set[str] = set()
    for raw_name, raw_schema in cast(Mapping[object, object], properties).items():
        if not isinstance(raw_name, str) or not isinstance(raw_schema, Mapping):
            raise ConfigurationError(f"{label} has an invalid {location} field")
        if location == "header":
            wire_name = raw_name.replace("_", "-")
            normalized_name = _request_parameter_wire_name(location, raw_name)
            if not _HEADER_NAME.fullmatch(wire_name):
                raise ConfigurationError(
                    f"{label} field {raw_name!r} is not a valid HTTP header name"
                )
            if normalized_name in _RESERVED_REQUEST_HEADERS:
                raise ConfigurationError(
                    f"{label} field {raw_name!r} declares transport-owned HTTP "
                    f"header {wire_name!r}"
                )
            if normalized_name in header_names:
                raise ConfigurationError(
                    f"{label} fields normalize to duplicate HTTP header name "
                    f"{wire_name!r}"
                )
            header_names.add(normalized_name)
        property_schema = cast(Mapping[str, Any], raw_schema)
        shapes = _parameter_schema_shapes(
            schema,
            property_schema,
            seen_refs=set(),
        )
        if check_required_nullable and shapes is not None and "null" in shapes:
            if location == "path":
                raise ConfigurationError(
                    f"{label} field {raw_name!r} accepts null, which cannot be "
                    "represented in a URL path"
                )
            if raw_name in required:
                raise ConfigurationError(
                    f"{label} field {raw_name!r} is required but accepts null; "
                    f"nullable {location} fields must have a default so None can "
                    "be represented by omission"
                )
        has_scalar = shapes is not None and "scalar" in shapes
        has_sequence = shapes is not None and "sequence" in shapes
        supported = (
            shapes is not None
            and shapes <= {"scalar", "sequence", "null"}
            and (has_scalar != has_sequence)
            and (location == "query" or (has_scalar and "sequence" not in shapes))
        )
        if not supported:
            expected = (
                "a scalar or an array of scalar values"
                if location == "query"
                else (
                    "one non-null scalar value"
                    if location == "path"
                    else "one scalar value"
                )
            )
            raise ConfigurationError(
                f"{label} field {raw_name!r} must serialize as {expected}"
            )
        fields.append((raw_name, property_schema))
    return tuple(fields)


def _request_parameter_wire_name(location: str, name: str) -> str:
    return name.replace("_", "-").casefold() if location == "header" else name


def _parameter_schema_shapes(
    root: Mapping[str, Any],
    schema: Mapping[str, Any],
    *,
    seen_refs: set[str],
) -> frozenset[str] | None:
    """Classify the HTTP wire shapes allowed by a parameter schema."""
    reference = schema.get("$ref")
    if isinstance(reference, str) and reference.startswith("#/"):
        if reference in seen_refs:
            return None
        target = _local_schema_reference(root, reference)
        return (
            _parameter_schema_shapes(
                root,
                target,
                seen_refs={*seen_refs, reference},
            )
            if target is not None
            else None
        )
    for union_key in ("anyOf", "oneOf"):
        choices = schema.get(union_key)
        if not isinstance(choices, list) or not choices:
            continue
        kinds: set[str] = set()
        for choice in cast(list[object], choices):
            if not isinstance(choice, Mapping):
                return None
            choice_shapes = _parameter_schema_shapes(
                root,
                cast(Mapping[str, Any], choice),
                seen_refs=set(seen_refs),
            )
            if choice_shapes is None:
                return None
            kinds.update(choice_shapes)
        return frozenset(kinds)

    schema_type = cast(object, schema.get("type"))
    raw_types: list[object] = (
        cast(list[object], schema_type)
        if isinstance(schema_type, list)
        else [schema_type]
    )
    if any(item is not None for item in raw_types):
        shapes: set[str] = set()
        for item in raw_types:
            if item == "null":
                shapes.add("null")
            elif isinstance(item, str) and item in _SCALAR_HEADER_TYPES:
                shapes.add("scalar")
            elif item == "array" and _array_items_are_non_null_scalar(
                root,
                schema,
                seen_refs=set(seen_refs),
            ):
                shapes.add("sequence")
            else:
                return None
        return frozenset(shapes)

    if "const" in schema:
        value = schema["const"]
        if value is None:
            return frozenset({"null"})
        if isinstance(value, str | int | float | bool):
            return frozenset({"scalar"})
        return None
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        shapes: set[str] = set()
        for value in cast(list[object], enum):
            if value is None:
                shapes.add("null")
            elif isinstance(value, str | int | float | bool):
                shapes.add("scalar")
            else:
                return None
        return frozenset(shapes)
    return None


def _array_items_are_non_null_scalar(
    root: Mapping[str, Any],
    schema: Mapping[str, Any],
    *,
    seen_refs: set[str],
) -> bool:
    items = schema.get("items")
    if isinstance(items, Mapping):
        if _parameter_schema_shapes(
            root,
            cast(Mapping[str, Any], items),
            seen_refs=set(seen_refs),
        ) != frozenset({"scalar"}):
            return False
    elif items is not None and items is not False:
        return False

    prefix_items = schema.get("prefixItems")
    if prefix_items is None:
        return isinstance(items, Mapping)
    if not isinstance(prefix_items, list) or not prefix_items:
        return False
    typed_prefix_items = cast(list[object], prefix_items)
    if any(
        not isinstance(item, Mapping)
        or _parameter_schema_shapes(
            root,
            cast(Mapping[str, Any], item),
            seen_refs=set(seen_refs),
        )
        != frozenset({"scalar"})
        for item in typed_prefix_items
    ):
        return False
    if isinstance(items, Mapping) or items is False:
        return True
    max_items = schema.get("maxItems")
    return (
        isinstance(max_items, int)
        and not isinstance(max_items, bool)
        and max_items <= len(typed_prefix_items)
    )


def query_parameter_is_sequence(
    root: Mapping[str, Any],
    schema: Mapping[str, Any],
    *,
    seen_refs: set[str],
) -> bool:
    """Whether a supported query field accepts repeated wire values."""
    shapes = _parameter_schema_shapes(root, schema, seen_refs=seen_refs)
    return shapes is not None and "sequence" in shapes and "scalar" not in shapes


def _local_schema_reference(
    root: Mapping[str, Any], reference: str
) -> Mapping[str, Any] | None:
    target: object = root
    for raw_part in reference[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, Mapping) or part not in target:
            return None
        target = cast(Mapping[object, object], target)[part]
    return cast(Mapping[str, Any], target) if isinstance(target, Mapping) else None


def render_response_header_value(name: str, value: object, *, label: str) -> str:
    if not isinstance(value, str | int | float | bool):
        raise ValueError(f"{label} header {name!r} must serialize to a scalar value")
    rendered = str(value).lower() if isinstance(value, bool) else str(value)
    if "\r" in rendered or "\n" in rendered:
        raise ValueError(f"{label} header {name!r} must not contain CR or LF")
    if rendered[:1] in {" ", "\t"} or rendered[-1:] in {" ", "\t"}:
        raise ValueError(
            f"{label} header {name!r} must not start or end with whitespace"
        )
    if any(ord(character) < 32 or ord(character) == 127 for character in rendered):
        raise ValueError(f"{label} header {name!r} must not contain control characters")
    try:
        rendered.encode("latin-1")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{label} header {name!r} must be Latin-1 encodable") from exc
    return rendered
