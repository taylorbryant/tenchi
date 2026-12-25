"""Build and validate HTTP request components before transport I/O."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

import httpx
from starlette.routing import compile_path

from ._client_validation import (
    client_adapter,
    encoded_header_input,
    encoded_query_input,
    parameter_serialization_copy,
    render_request_header_value,
    serialized_parameter_values,
    type_name,
    validate_parameter_round_trip,
)
from ._http_parameters import PATH_PARAMETER
from ._media_types import (
    MediaTypeError,
    is_json_media_type,
    is_text_media_type,
    text_charset,
)
from ._request_numbers import check_finite, check_json_numbers
from .contracts import Contract
from .errors import ConfigurationError


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


def reject_undeclared(
    contract: Contract[Any, Any],
    params: Any,
    query: Any,
    headers: Any,
    request: Any,
) -> None:
    """Supplying an input the contract has no slot for is a wiring
    mistake; dropping it silently would hide contract drift."""
    supplied = {
        "params": (params, contract.params),
        "query": (query, contract.query),
        "headers": (headers, contract.headers),
        "request": (request, contract.request),
    }
    for name, (value, declared) in supplied.items():
        omitted = value is UNSET if name == "request" else value is None
        if not omitted and declared is None:
            raise TypeError(
                f"{contract.name} does not declare {name}=; the value "
                "passed to call() would be silently dropped"
            )


def build_path(contract: Contract[Any, Any], params: Any) -> str:
    if contract.params is None:
        return contract.path
    if params is None:
        raise TypeError(
            f"{contract.name} declares params={type_name(contract.params)}; "
            "pass params= to call()"
        )
    adapter = client_adapter(contract.params, contract=contract, slot="params")
    validated = adapter.validate_python(params)
    check_finite(validated)
    serialization_value = parameter_serialization_copy(
        validated,
        label=f"{contract.name}: params",
    )
    values = serialized_parameter_values(
        adapter,
        adapter.dump_python(serialization_value, mode="json", by_alias=True),
        location="path",
        label=f"{contract.name}: params",
    )
    rendered: dict[str, str] = {}
    _, _, converters = compile_path(contract.path)
    for key, value in values.items():
        rendered_value = str(value) if value is not None else ""
        if not rendered_value:
            raise ValueError(
                f"{contract.name}: path parameter {key!r} must be a "
                f"non-empty value, got {value!r}"
            )
        if any(segment in {".", ".."} for segment in rendered_value.split("/")):
            raise ValueError(
                f"{contract.name}: path parameter {key!r} must not be a "
                "dot segment or contain dot segments"
            )
        converter = converters.get(key)
        if (
            converter is not None
            and re.fullmatch(converter.regex, rendered_value) is None
        ):
            raise ValueError(
                f"{contract.name}: path parameter {key!r} does not match "
                "its declared path converter"
            )
        rendered[key] = rendered_value
    validate_parameter_round_trip(
        adapter,
        validated,
        {key: converters[key].convert(value) for key, value in rendered.items()},
        label=f"{contract.name}: params",
    )
    encoded = {key: quote(value, safe="") for key, value in rendered.items()}
    url = PATH_PARAMETER.sub(
        lambda match: encoded.get(match.group(1), match.group(0)), contract.path
    )
    unfilled = [match.group(1) for match in PATH_PARAMETER.finditer(url)]
    if unfilled:
        raise ValueError(
            f"{contract.name}: params left path segments unfilled: {unfilled}"
        )
    return url


def build_query(
    contract: Contract[Any, Any], query: Any, *, defaults: httpx.QueryParams
) -> dict[str, Any] | None:
    if contract.query is None:
        return None
    adapter = client_adapter(contract.query, contract=contract, slot="query")
    if query is None:
        check_finite(adapter.validate_python(encoded_query_input(adapter, defaults)))
        return None
    validated = adapter.validate_python(query)
    check_finite(validated)
    serialization_value = parameter_serialization_copy(
        validated,
        label=f"{contract.name}: query",
    )
    typed_values = serialized_parameter_values(
        adapter,
        adapter.dump_python(
            serialization_value,
            mode="json",
            by_alias=True,
            exclude_none=True,
        ),
        location="query",
        label=f"{contract.name}: query",
    )
    effective = defaults.merge(typed_values)
    validate_parameter_round_trip(
        adapter,
        validated,
        encoded_query_input(adapter, effective),
        label=f"{contract.name}: query",
    )
    return typed_values


def build_body(
    contract: Contract[Any, Any], request: Any
) -> tuple[bytes | None, dict[str, str] | None]:
    if contract.request is None:
        return None, None
    if request is UNSET:
        raise TypeError(
            f"{contract.name} declares a request type; pass request= to call()"
        )
    adapter = client_adapter(contract.request, contract=contract, slot="request")
    validated = adapter.validate_python(request)
    check_finite(validated)
    if is_json_media_type(contract.request_media_type):
        content: bytes = adapter.dump_json(validated, by_alias=True)
        check_json_numbers(content)
    elif isinstance(validated, bytes):
        content = validated
    elif isinstance(validated, str):
        try:
            charset = (
                text_charset(contract.request_media_type)
                if is_text_media_type(contract.request_media_type)
                else "utf-8"
            )
        except MediaTypeError as exc:
            raise ConfigurationError(
                f"{contract.name}: invalid request media type: {exc}"
            ) from exc
        try:
            content = validated.encode(charset)
        except LookupError as exc:
            raise ConfigurationError(
                f"{contract.name}: unsupported request charset {charset!r}"
            ) from exc
        except UnicodeEncodeError as exc:
            raise ValueError(
                f"{contract.name}: request text cannot be encoded as {charset!r}"
            ) from exc
    else:
        # Silently sending JSON labeled as another media type would
        # produce a body the server rejects with no hint why.
        raise TypeError(
            f"{contract.name}: cannot encode "
            f"{type(validated).__name__} as "
            f"{contract.request_media_type}; non-JSON request media "
            "types require str or bytes request types"
        )
    return content, {"content-type": contract.request_media_type}


def build_headers(
    contract: Contract[Any, Any],
    headers: Any,
    content_headers: dict[str, str] | None,
    *,
    configured_headers: Mapping[str, str],
    http_headers: httpx.Headers,
) -> dict[str, str] | None:
    merged = dict(content_headers or {})
    if contract.headers is not None:
        adapter = client_adapter(contract.headers, contract=contract, slot="headers")
        configured = dict(configured_headers)
        configured.update(merged)
        validated = adapter.validate_python(
            encoded_header_input(adapter, configured) if headers is None else headers
        )
        check_finite(validated)
        serialization_value = parameter_serialization_copy(
            validated,
            label=f"{contract.name}: headers",
        )
        values = serialized_parameter_values(
            adapter,
            adapter.dump_python(
                serialization_value,
                mode="json",
                by_alias=True,
                exclude_none=True,
            ),
            location="header",
            label=f"{contract.name}: headers",
        )
        rendered = {
            field.replace("_", "-"): render_request_header_value(
                field.replace("_", "-"),
                value,
                label=f"{contract.name}: headers",
            )
            for field, value in values.items()
        }
        effective = dict(http_headers)
        effective.update(merged)
        effective.update(rendered)
        validate_parameter_round_trip(
            adapter,
            validated,
            encoded_header_input(adapter, effective),
            label=f"{contract.name}: headers",
        )
        merged.update(rendered)
    return merged or None
