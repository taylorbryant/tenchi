"""Validate and encode successful responses inside the request scope."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, cast

from jsonschema.protocols import Validator
from pydantic import TypeAdapter
from starlette.responses import Response

from ._http_parameters import (
    render_response_header_value as _render_response_header_value,
)
from ._http_parameters import response_header_fields as _response_header_fields
from ._media_types import (
    is_json_media_type,
    is_text_media_type,
    media_type_parts,
    text_charset,
)
from ._server_bindings import BoundRoute
from .errors import (
    ERROR_SOURCE_HEADER,
    REQUEST_ID_HEADER,
)
from .responses import (
    PresentedResponse,
    _is_unset,  # pyright: ignore[reportPrivateUsage]
)


def validated_payload(
    adapter: TypeAdapter[Any] | None,
    value: Any,
    *,
    media_type: str | None,
    schema_validator: Validator | None,
) -> tuple[Any, bytes | str | None]:
    if adapter is None:
        return None, None
    validated = adapter.validate_python(value)
    assert media_type is not None
    if is_json_media_type(media_type):
        payload = adapter.dump_json(validated, by_alias=True, warnings="error")
        assert schema_validator is not None
        schema_validator.validate(json.loads(payload))
        # Existing Pydantic instances may be trusted by validate_python().
        # Re-read the bytes through the same boundary as the typed client,
        # checking custom validators as well as the published JSON Schema.
        adapter.validate_json(payload)
        return validated, payload
    if isinstance(validated, str) and is_text_media_type(media_type):
        return validated, validated.encode(text_charset(media_type))
    if isinstance(validated, bytes | str):
        return validated, validated
    raise ValueError(
        f"non-JSON response media type {media_type!r} requires str or bytes, "
        f"got {type(validated).__name__}"
    )


def _validate_passthrough_header_values(response: Response, *, label: str) -> None:
    """Apply Tenchi's response-header safety rules to every raw header."""
    for raw_name, raw_value in response.raw_headers:
        _render_response_header_value(
            raw_name.decode("latin-1"),
            raw_value.decode("latin-1"),
            label=label,
        )


def validated_response_headers(
    adapter: TypeAdapter[Any] | None,
    names: frozenset[str],
    required: frozenset[str],
    value: Any,
    *,
    label: str,
) -> dict[str, str]:
    if adapter is None:
        return {}
    validated = adapter.validate_python(value)
    dumped = adapter.dump_python(
        validated,
        mode="json",
        by_alias=True,
        exclude_none=True,
    )
    if not isinstance(dumped, Mapping):
        raise ValueError("response headers must serialize to a mapping")
    rendered: dict[str, str] = {}
    for raw_name, raw_value in cast(Mapping[object, object], dumped).items():
        if not isinstance(raw_name, str):
            raise ValueError("response header names must be strings")
        name = raw_name.replace("_", "-")
        if name.casefold() not in names:
            raise ValueError(
                f"response header {name!r} was not declared by the response header type"
            )
        rendered[name] = _render_response_header_value(
            name,
            raw_value,
            label=label,
        )
    missing = required - {name.casefold() for name in rendered}
    if missing:
        raise ValueError(f"required response headers were omitted: {sorted(missing)}")
    return rendered


def response_from_payload(
    payload: bytes | str | None,
    *,
    status: int,
    media_type: str | None,
    headers: Mapping[str, str],
) -> Response:
    if payload is None:
        return Response(status_code=status, headers=headers)
    return Response(
        payload,
        status_code=status,
        media_type=media_type,
        headers=headers,
    )


def presented_response(
    bound: BoundRoute,
    presented: object,
    *,
    request_id: str,
) -> Response:
    contract = bound.route.contract
    if not isinstance(presented, PresentedResponse):
        raise ValueError(
            f"presenter returned {type(presented).__name__}, not PresentedResponse"
        )
    selected = next(
        (
            outcome
            for outcome in bound.responses
            if outcome.definition is presented.definition
        ),
        None,
    )
    if selected is None:
        raise ValueError(
            "presenter selected a ResponseDef that is not declared by the contract"
        )
    definition = selected.definition
    if definition.passthrough:
        if (
            presented.response is None
            or not _is_unset(presented.body)
            or not _is_unset(presented.headers)
        ):
            raise ValueError("malformed passthrough PresentedResponse")
        response = presented.response
        if ERROR_SOURCE_HEADER in response.headers:
            del response.headers[ERROR_SOURCE_HEADER]
        if REQUEST_ID_HEADER in response.headers:
            del response.headers[REQUEST_ID_HEADER]
        if response.status_code != definition.status:
            raise ValueError(
                f"passthrough response status {response.status_code} does not match "
                f"declared status {definition.status}"
            )
        label = f"route {contract.name!r} response status {definition.status}"
        _validate_passthrough_header_values(response, label=label)
        if definition.body is None and getattr(response, "body", None) != b"":
            raise ValueError(
                "passthrough response cannot prove an empty body for a definition "
                "that declares no response body"
            )
        if definition.body is not None:
            actual = response.headers.get("content-type")
            assert definition.media_type is not None
            expected_essence, expected_parameters = media_type_parts(
                definition.media_type
            )
            actual_essence, actual_parameters = (
                media_type_parts(actual) if actual else ("", {})
            )
            parameter_mismatch = any(
                actual_parameters.get(name) != value
                for name, value in expected_parameters.items()
            )
            if actual_essence != expected_essence or parameter_mismatch:
                raise ValueError(
                    f"passthrough response content type {actual!r} does not match "
                    f"declared media type {definition.media_type!r}"
                )
        header_input: dict[str, str] | None = None
        if selected.response_headers_adapter is not None:
            header_input = {
                raw_name: value
                for raw_name, wire_name, _, _ in _response_header_fields(
                    selected.response_headers_adapter.json_schema(
                        mode="serialization", by_alias=True
                    ),
                    label=label,
                )
                if (value := response.headers.get(wire_name)) is not None
            }
            selected.response_headers_adapter.validate_python(header_input)
        unmanaged = {"content-length", "content-type", "set-cookie"}
        undeclared = {
            name.casefold()
            for name in response.headers
            if name.casefold() not in selected.response_header_names | unmanaged
        }
        if undeclared:
            raise ValueError(
                f"passthrough response emitted undeclared headers: {sorted(undeclared)}"
            )
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    if presented.response is not None:
        raise ValueError("ordinary PresentedResponse cannot carry response=")
    if (definition.body is None) != _is_unset(presented.body):
        raise ValueError("presented body does not match the selected declaration")
    if (definition.headers is None) != _is_unset(presented.headers):
        raise ValueError("presented headers do not match the selected declaration")
    _, payload = validated_payload(
        selected.response_adapter,
        None if _is_unset(presented.body) else presented.body,
        media_type=definition.media_type,
        schema_validator=selected.response_validator,
    )
    response_headers = {REQUEST_ID_HEADER: request_id}
    response_headers.update(
        validated_response_headers(
            selected.response_headers_adapter,
            selected.response_header_names,
            selected.required_response_headers,
            None if _is_unset(presented.headers) else presented.headers,
            label=f"route {contract.name!r} response status {definition.status}",
        )
    )
    return response_from_payload(
        payload,
        status=definition.status,
        media_type=definition.media_type,
        headers=response_headers,
    )
