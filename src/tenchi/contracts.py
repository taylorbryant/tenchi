"""Contract declarations for the HTTP boundary.

A contract is pure data: method, path, the types validated at the boundary,
the successful response status, and the application errors the route is
allowed to return. Validation itself happens in the server, which builds Pydantic
``TypeAdapter`` instances from these declarations, so any type Pydantic can
validate works as a request, params, or response type — models, dataclasses,
``list[Model]``, and so on.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from math import isfinite
from types import UnionType
from typing import Any, Generic, Protocol, Union, cast, get_args, get_origin, overload

from typing_extensions import TypeVar

from ._http_parameters import IDEMPOTENCY_KEY_HEADER as _IDEMPOTENCY_KEY_HEADER
from ._http_parameters import PATH_PARAMETER as _PATH_PARAMETER
from ._media_types import (
    MediaTypeError,
    validate_body_media_type,
    validate_media_type,
)
from .errors import (
    ConfigurationError,
    ErrorDef,
    _validated_error_defs,  # pyright: ignore[reportPrivateUsage]
)
from .responses import (
    ResponseDef,
    _validate_example_items,  # pyright: ignore[reportPrivateUsage]
    _validated_examples,  # pyright: ignore[reportPrivateUsage]
    _validated_response_defs,  # pyright: ignore[reportPrivateUsage]
)

ResponseT = TypeVar("ResponseT", default=Any)
ResponseHeadersT = TypeVar("ResponseHeadersT", default=None)
_ResponseBodyCo = TypeVar("_ResponseBodyCo", covariant=True)
_ResponseHeadersCo = TypeVar("_ResponseHeadersCo", covariant=True)


class _ResponseDefView(Protocol[_ResponseBodyCo, _ResponseHeadersCo]):
    """Covariant view used only to infer a contract's aggregate types.

    ``ResponseDef`` itself remains invariant so ``present()`` rejects a body
    or header value of the wrong type instead of widening both arguments to a
    union. The structural view lets a heterogeneous tuple infer that union at
    contract declaration time without exposing a second public abstraction.
    """

    @property
    def body(self) -> type[_ResponseBodyCo] | UnionType | None: ...

    @property
    def headers(self) -> type[_ResponseHeadersCo] | UnionType | None: ...

    @property
    def _tenchi_response_definition(self) -> None: ...


_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass(frozen=True)
class Contract(Generic[ResponseT, ResponseHeadersT]):
    """One declared HTTP operation.

    Build these with :func:`contract` rather than instantiating directly.
    """

    method: str
    path: str
    request: type[Any] | UnionType | None = None
    params: type[Any] | UnionType | None = None
    query: type[Any] | UnionType | None = None
    headers: type[Any] | UnionType | None = None
    response: type[ResponseT] | UnionType | None = None
    response_headers: type[ResponseHeadersT] | UnionType | None = None
    request_examples: tuple[tuple[str, object], ...] = ()
    response_examples: tuple[tuple[str, object], ...] = ()
    status: int = 200
    errors: tuple[ErrorDef, ...] = ()
    name: str = field(default="")
    request_media_type: str = "application/json"
    response_media_type: str = "application/json"
    summary: str | None = None
    description: str | None = None
    tags: tuple[str, ...] = ()
    public: bool = False
    webhook: bool = False
    idempotency_key: bool = False
    deprecated: bool | datetime = False
    sunset: datetime | None = None
    max_request_bytes: int | None = None
    responses: tuple[ResponseDef[Any, Any], ...] = ()
    timeout: float | None = None
    _binding_key: object = field(
        default_factory=object,
        init=False,
        repr=False,
        compare=False,
    )
    """Identity retained when route groups amend paths or declared errors."""

    def __post_init__(self) -> None:
        _validate_no_body_status(
            path=self.path,
            response=self.response,
            status=self.status,
            has_response_definitions=bool(self.responses),
        )
        _validate_idempotency_declaration(
            method=self.method,
            path=self.path,
            headers=self.headers,
            idempotency_key=self.idempotency_key,
        )
        _validate_example_items(
            self.request_examples,
            label=f"contract(path={self.path!r}) request_examples",
        )
        _validate_example_items(
            self.response_examples,
            label=f"contract(path={self.path!r}) response_examples",
        )
        _validate_example_body_declarations(
            path=self.path,
            request=self.request,
            response=self.response,
            has_response_definitions=bool(self.responses),
            request_examples=self.request_examples,
            response_examples=self.response_examples,
        )
        _validate_body_media_pairings(
            path=self.path,
            request=self.request,
            response=self.response,
            request_media_type=self.request_media_type,
            response_media_type=self.response_media_type,
            has_response_definitions=bool(self.responses),
        )

    def declares_error(self, definition: ErrorDef) -> bool:
        """Whether this contract declares the given error as expected."""
        return definition in self.errors


@overload
def contract(
    *,
    method: str,
    path: str,
    request: type[Any] | UnionType | None = None,
    params: type[Any] | UnionType | None = None,
    query: type[Any] | UnionType | None = None,
    headers: type[Any] | UnionType | None = None,
    response: type[ResponseT] | UnionType | None = None,
    response_headers: type[ResponseHeadersT] | UnionType | None = None,
    request_examples: Mapping[str, object] | None = None,
    response_examples: Mapping[str, object] | None = None,
    status: int = 200,
    errors: Sequence[ErrorDef] = (),
    name: str | None = None,
    request_media_type: str = "application/json",
    response_media_type: str = "application/json",
    summary: str | None = None,
    description: str | None = None,
    tags: Sequence[str] = (),
    public: bool = False,
    webhook: bool = False,
    idempotency_key: bool = False,
    deprecated: bool | datetime = False,
    sunset: datetime | None = None,
    max_request_bytes: int | None = None,
    responses: tuple[()] = (),
    timeout: float | None = None,
) -> Contract[ResponseT, ResponseHeadersT]: ...


@overload
def contract(
    *,
    method: str,
    path: str,
    request: type[Any] | UnionType | None = None,
    params: type[Any] | UnionType | None = None,
    query: type[Any] | UnionType | None = None,
    headers: type[Any] | UnionType | None = None,
    response: None = None,
    response_headers: None = None,
    request_examples: Mapping[str, object] | None = None,
    response_examples: None = None,
    status: int = 200,
    errors: Sequence[ErrorDef] = (),
    name: str | None = None,
    request_media_type: str = "application/json",
    response_media_type: str = "application/json",
    summary: str | None = None,
    description: str | None = None,
    tags: Sequence[str] = (),
    public: bool = False,
    webhook: bool = False,
    idempotency_key: bool = False,
    deprecated: bool | datetime = False,
    sunset: datetime | None = None,
    max_request_bytes: int | None = None,
    responses: Sequence[_ResponseDefView[ResponseT, ResponseHeadersT]],
    timeout: float | None = None,
) -> Contract[ResponseT, ResponseHeadersT]: ...


def contract(  # pyright: ignore[reportInconsistentOverload]
    *,
    method: str,
    path: str,
    request: type[Any] | UnionType | None = None,
    params: type[Any] | UnionType | None = None,
    query: type[Any] | UnionType | None = None,
    headers: type[Any] | UnionType | None = None,
    response: type[ResponseT] | UnionType | None = None,
    response_headers: type[ResponseHeadersT] | UnionType | None = None,
    request_examples: Mapping[str, object] | None = None,
    response_examples: Mapping[str, object] | None = None,
    status: int = 200,
    errors: Sequence[ErrorDef] = (),
    name: str | None = None,
    request_media_type: str = "application/json",
    response_media_type: str = "application/json",
    summary: str | None = None,
    description: str | None = None,
    tags: Sequence[str] = (),
    public: bool = False,
    webhook: bool = False,
    idempotency_key: bool = False,
    deprecated: bool | datetime = False,
    sunset: datetime | None = None,
    max_request_bytes: int | None = None,
    responses: Sequence[ResponseDef[Any, Any]] = (),
    timeout: float | None = None,
) -> Contract[ResponseT, ResponseHeadersT]:
    """Declare an HTTP contract.

    Args:
        method: HTTP method, such as ``"POST"``.
        path: Route path. Path parameters use ``{name}`` segments, for
            example ``"/todos/{todo_id}"``.
        request: Type validated from the JSON request body. The validated
            value is passed to the use case as its ``request`` argument.
        params: Type validated from the path parameters, usually a Pydantic
            model with one field per ``{name}`` segment. Passed to the use
            case as its ``params`` argument.
        query: Type validated from the URL query string, usually a Pydantic
            model whose fields have defaults. Passed to the use case as its
            ``query`` argument. Values arrive as strings (or lists of
            strings for repeated keys) and are coerced by Pydantic.
        headers: Type validated from the request headers, passed to the use
            case as its ``headers`` argument. Underscores in field names map
            to hyphens on the wire, so ``x_api_key`` reads ``X-Api-Key``;
            Pydantic field aliases are also honored case-insensitively as
            HTTP header names. Repeated headers keep the last value.
        response: Successful wire body type for a singular response. The use
            case result is validated against it before serialization. Omit it
            when declaring ``responses=``; Tenchi derives the aggregate typed
            client body from those definitions. ``None`` means an empty body.
        response_headers: Object-shaped type describing application-owned
            headers on a singular successful response. A bound route must provide a
            pure ``response_headers=`` projector that derives this value from
            the validated use-case result. Field aliases are the wire names;
            underscores otherwise become hyphens. The type must declare a
            fixed set of fields that validate and serialize under the same
            names, and each field must serialize to one scalar value. Dynamic
            extra fields and framework-owned header names are rejected.
        request_examples: Named example request values for OpenAPI. Values are
            validated, serialized, and revalidated through ``request`` when the
            document is generated, so published examples use the real wire
            aliases and cannot drift from the receiving boundary or published
            schema.
        response_examples: Named example response values for a singular
            response. Put examples for multi-response contracts on each
            :func:`tenchi.responses.response` definition instead.
        status: Singular successful status code between 200 and 399. Defaults
            to 200. Response definitions carry their own statuses when
            ``responses=`` is used.
            Statuses 204, 205, and 304 require ``response=None``.
        errors: Application errors this route is expected to return. Expected
            errors are mapped to their HTTP status; undeclared ``AppError``
            instances are treated as internal server errors.
        name: Optional stable name, defaulting to ``"METHOD path"``.
        request_media_type: Media type of the request body. The default,
            ``application/json``, validates the body as JSON. ``text/*``
            types validate the decoded text, and any other type (such as
            ``application/octet-stream``) validates the raw bytes — pair
            them with ``request=str`` and ``request=bytes`` respectively.
            A missing or mismatched wire ``Content-Type`` receives the
            framework's 415 response before body decoding.
        response_media_type: Media type of the singular successful response. Non-JSON
            types send ``bytes`` results as-is; ``text/*`` string results use
            the declared charset (UTF-8 by default). The typed client requires
            successful responses to carry the declared type and strictly
            decodes text with its wire charset.
        summary: Short one-line summary for documentation.
        description: Longer documentation text. When omitted, OpenAPI
            generation falls back to the bound use case's docstring.
        tags: Documentation tags grouping related operations.
        public: Whether authentication hooks should treat the operation as
            public. Tenchi exposes this metadata to hooks and uses it to exempt
            the operation from global OpenAPI security; it does not perform
            authentication itself. Defaults to ``False``.
        webhook: Require an exact-body verifier binding for this contract.
            ``create_app()`` refuses to compose the route until a matching
            ``webhook(contract, verifier)`` is supplied. The verifier runs
            before request parsing and may attach a verified service identity
            to the application context.
        idempotency_key: Document that this unsafe operation implements
            idempotent replay through a required non-empty string
            ``Idempotency-Key``
            request header. Tenchi verifies that header declaration and emits
            machine-readable OpenAPI metadata; the application still owns the
            durable idempotency implementation.
        deprecated: Mark the operation as deprecated. Pass an aware
            datetime (the instant deprecation took effect) to send an
            RFC 9745 ``Deprecation: @<unix-timestamp>`` response header;
            ``True`` sends the legacy ``Deprecation: true`` form. Either
            way OpenAPI documents the operation as deprecated.
        sunset: The instant the route is scheduled for removal (an
            aware datetime). Emitted as an RFC 8594 ``Sunset`` response
            header and as ``x-sunset`` in the OpenAPI document. Implies
            nothing by itself — pair it with ``deprecated`` when the
            route is already discouraged.
        max_request_bytes: Per-route ceiling on the request body size,
            overriding ``create_app(max_request_bytes=...)`` with a
            finite ceiling (there is no per-route "unlimited"; to
            uncap everything pass ``max_request_bytes=None`` to
            ``create_app``). Bodies over the ceiling are rejected with
            the framework's 413 before validation runs. Only meaningful
            on contracts that declare a ``request`` type.
        responses: Response definitions for routes with multiple successful
            statuses or controlled Starlette response passthrough. Their body
            and header types determine the contract's aggregate typed-client
            result, so do not also pass ``response=`` or ``response_headers=``.
            A bound route supplies a typed ``present=`` function to select a
            definition. When omitted, the singular declarations above apply.
        timeout: Seconds before Tenchi cooperatively cancels the request scope,
            including context acquisition, hooks, validation, and the use case.
            Tenchi waits for cancellation cleanup before returning its framework
            504, so cleanup is never abandoned and total wall time can exceed
            this deadline when cleanup itself takes time.
    """
    _validate_runtime_options(
        method=method,
        path=path,
        status=status,
        request_media_type=request_media_type,
        response_media_type=response_media_type,
        name=name,
        summary=summary,
        description=description,
        public=public,
        webhook=webhook,
        deprecated=deprecated,
        sunset=sunset,
        max_request_bytes=max_request_bytes,
        timeout=timeout,
    )
    declared_errors = _validated_error_defs(
        errors, label=f"contract(path={path!r}) errors"
    )
    declared_tags = _validated_tags(tags, path=path)
    declared_responses = _validated_response_defs(
        responses, label=f"contract(path={path!r}) responses"
    )
    declared_request_examples = _validated_examples(
        request_examples,
        label=f"contract(path={path!r}) request_examples",
    )
    declared_response_examples = _validated_examples(
        response_examples,
        label=f"contract(path={path!r}) response_examples",
    )

    normalized_method = method.upper()
    if normalized_method not in _METHODS:
        raise ConfigurationError(
            f"contract(path={path!r}): unsupported HTTP method {method!r}"
        )
    if not path.startswith("/"):
        raise ConfigurationError(f"contract path must start with '/', got {path!r}")
    _validate_path_template(path)
    if not 200 <= status <= 399:
        raise ConfigurationError(
            f"contract(path={path!r}): status must be between 200 and 399, got {status}"
        )
    if not request_media_type.strip() or not response_media_type.strip():
        raise ConfigurationError(
            f"contract(path={path!r}): media types must be non-empty"
        )
    for label, media_type in (
        ("request_media_type", request_media_type),
        ("response_media_type", response_media_type),
    ):
        try:
            validate_media_type(media_type)
        except MediaTypeError as exc:
            raise ConfigurationError(
                f"contract(path={path!r}): {label} is invalid: {exc}"
            ) from exc
    if sunset is not None and sunset.tzinfo is None:
        raise ConfigurationError(
            f"contract(path={path!r}): sunset must be timezone-aware so the "
            "Sunset header is unambiguous"
        )
    if isinstance(deprecated, datetime) and deprecated.tzinfo is None:
        raise ConfigurationError(
            f"contract(path={path!r}): a deprecated datetime must be "
            "timezone-aware so the Deprecation header is unambiguous"
        )
    if max_request_bytes is not None and max_request_bytes <= 0:
        raise ConfigurationError(
            f"contract(path={path!r}): max_request_bytes must be positive, "
            f"got {max_request_bytes}"
        )
    if max_request_bytes is not None and request is None:
        raise ConfigurationError(
            f"contract(path={path!r}): max_request_bytes is set but the "
            "contract declares no request type; the ceiling would never "
            "apply"
        )
    if webhook and request is None:
        raise ConfigurationError(
            f"contract(path={path!r}): webhook=True requires a request type"
        )
    _validate_idempotency_declaration(
        method=normalized_method,
        path=path,
        headers=headers,
        idempotency_key=idempotency_key,
    )
    _validate_example_body_declarations(
        path=path,
        request=request,
        response=response,
        has_response_definitions=bool(declared_responses),
        request_examples=declared_request_examples,
        response_examples=declared_response_examples,
    )
    _validate_body_media_pairings(
        path=path,
        request=request,
        response=response,
        request_media_type=request_media_type,
        response_media_type=response_media_type,
        has_response_definitions=bool(declared_responses),
    )
    if timeout is not None and (timeout <= 0 or not isfinite(timeout)):
        raise ConfigurationError(
            f"contract(path={path!r}): timeout must be finite and positive, "
            f"got {timeout!r}"
        )
    resolved_response: type[Any] | UnionType | None = response
    resolved_response_headers: type[Any] | UnionType | None = response_headers
    if declared_responses:
        if response is not None or response_headers is not None:
            raise ConfigurationError(
                f"contract(path={path!r}): responses derive the aggregate body "
                "and headers; do not also pass response= or response_headers="
            )
        if status != 200:
            raise ConfigurationError(
                f"contract(path={path!r}): status= is only valid for a singular "
                "response; each response definition carries its own status"
            )
        if response_media_type != "application/json":
            raise ConfigurationError(
                f"contract(path={path!r}): response_media_type= is only valid "
                "for a singular response; set media_type= on each definition"
            )
        resolved_response = _aggregate_annotation(
            tuple(definition.body for definition in declared_responses)
        )
        resolved_response_headers = _aggregate_annotation(
            tuple(definition.headers for definition in declared_responses)
        )
    return Contract(
        method=normalized_method,
        path=path,
        request=request,
        params=params,
        query=query,
        headers=headers,
        response=resolved_response,
        request_examples=declared_request_examples,
        response_examples=declared_response_examples,
        response_headers=resolved_response_headers,
        status=status,
        errors=declared_errors,
        name=name or f"{normalized_method} {path}",
        request_media_type=request_media_type,
        response_media_type=response_media_type,
        summary=summary,
        description=description,
        tags=declared_tags,
        public=public,
        webhook=webhook,
        idempotency_key=idempotency_key,
        deprecated=deprecated,
        sunset=sunset,
        max_request_bytes=max_request_bytes,
        responses=declared_responses,
        timeout=timeout,
    )


def _validate_idempotency_declaration(
    *,
    method: object,
    path: object,
    headers: object,
    idempotency_key: object,
) -> None:
    if not isinstance(idempotency_key, bool):
        raise ConfigurationError(
            f"contract(path={path!r}): idempotency_key must be a bool, got "
            f"{type(idempotency_key).__name__}"
        )
    if not idempotency_key:
        return
    if method not in _METHODS - _SAFE_METHODS:
        raise ConfigurationError(
            f"contract(path={path!r}): idempotency_key=True is only valid for "
            "unsafe methods"
        )
    if headers is None:
        raise ConfigurationError(
            f"contract(path={path!r}): idempotency_key=True requires a headers "
            f"type with a required string {_IDEMPOTENCY_KEY_HEADER!r} field"
        )


def _validate_example_body_declarations(
    *,
    path: object,
    request: object,
    response: object,
    has_response_definitions: bool,
    request_examples: object,
    response_examples: object,
) -> None:
    if request_examples and request is None:
        raise ConfigurationError(
            f"contract(path={path!r}): request_examples were provided but the "
            "contract declares no request type"
        )
    if response_examples and (response is None or has_response_definitions):
        reason = (
            "the contract uses response definitions; put examples= on each "
            "response definition"
            if has_response_definitions
            else "the contract declares no response body"
        )
        raise ConfigurationError(
            f"contract(path={path!r}): response_examples were provided but {reason}"
        )


def _validate_body_media_pairings(
    *,
    path: object,
    request: object,
    response: object,
    request_media_type: object,
    response_media_type: object,
    has_response_definitions: bool,
) -> None:
    if request is not None and isinstance(request_media_type, str):
        try:
            validate_body_media_type(
                request,
                request_media_type,
                label="request body",
                response_body=False,
            )
        except MediaTypeError as exc:
            raise ConfigurationError(f"contract(path={path!r}): {exc}") from exc
    if (
        response is not None
        and not has_response_definitions
        and isinstance(response_media_type, str)
    ):
        try:
            validate_body_media_type(
                response,
                response_media_type,
                label="response body",
                response_body=True,
            )
        except MediaTypeError as exc:
            raise ConfigurationError(f"contract(path={path!r}): {exc}") from exc


def _validate_no_body_status(
    *,
    path: str,
    response: object,
    status: object,
    has_response_definitions: bool,
) -> None:
    if (
        not has_response_definitions
        and status in (204, 205, 304)
        and response is not None
    ):
        raise ConfigurationError(
            f"contract(path={path!r}): status {status} cannot declare a response body"
        )


def _validate_runtime_options(
    *,
    method: object,
    path: object,
    status: object,
    request_media_type: object,
    response_media_type: object,
    name: object,
    summary: object,
    description: object,
    public: object,
    webhook: object,
    deprecated: object,
    sunset: object,
    max_request_bytes: object,
    timeout: object,
) -> None:
    """Frame malformed dynamically supplied options as configuration errors."""
    if not isinstance(method, str):
        raise ConfigurationError(
            f"contract(path={path!r}): method must be a string, got "
            f"{type(method).__name__}"
        )
    if not isinstance(path, str):
        raise ConfigurationError(
            f"contract: path must be a string, got {type(path).__name__}"
        )
    if not isinstance(status, int) or isinstance(status, bool):
        raise ConfigurationError(
            f"contract(path={path!r}): status must be an int, got "
            f"{type(status).__name__}"
        )
    if not isinstance(request_media_type, str) or not isinstance(
        response_media_type, str
    ):
        raise ConfigurationError(
            f"contract(path={path!r}): media types must be strings"
        )
    for label, value in (
        ("name", name),
        ("summary", summary),
        ("description", description),
    ):
        if value is not None and not isinstance(value, str):
            raise ConfigurationError(
                f"contract(path={path!r}): {label} must be a string or None, "
                f"got {type(value).__name__}"
            )
    if not isinstance(public, bool):
        raise ConfigurationError(
            f"contract(path={path!r}): public must be a bool, got "
            f"{type(public).__name__}"
        )
    if not isinstance(webhook, bool):
        raise ConfigurationError(
            f"contract(path={path!r}): webhook must be a bool, got "
            f"{type(webhook).__name__}"
        )
    if sunset is not None and not isinstance(sunset, datetime):
        raise ConfigurationError(
            f"contract(path={path!r}): sunset must be a datetime or None, got "
            f"{type(sunset).__name__}"
        )
    if not isinstance(deprecated, (bool, datetime)):
        raise ConfigurationError(
            f"contract(path={path!r}): deprecated must be a bool or datetime, got "
            f"{type(deprecated).__name__}"
        )
    if max_request_bytes is not None and (
        not isinstance(max_request_bytes, int) or isinstance(max_request_bytes, bool)
    ):
        raise ConfigurationError(
            f"contract(path={path!r}): max_request_bytes must be an int or None, "
            f"got {type(max_request_bytes).__name__}"
        )
    if timeout is not None and (
        not isinstance(timeout, int | float) or isinstance(timeout, bool)
    ):
        raise ConfigurationError(
            f"contract(path={path!r}): timeout must be a number or None, got "
            f"{type(timeout).__name__}"
        )


def _annotation_members(annotation: object) -> tuple[object, ...]:
    normalized = type(None) if annotation is None else annotation
    origin = get_origin(normalized)
    if origin is Union or origin is UnionType:
        return cast(tuple[object, ...], get_args(normalized))
    return (normalized,)


def _aggregate_annotation(
    annotations: tuple[type[Any] | UnionType | None, ...],
) -> type[Any] | UnionType | None:
    members: list[object] = []
    for annotation in annotations:
        for member in _annotation_members(annotation):
            if member not in members:
                members.append(member)
    if members == [type(None)]:
        return None
    if len(members) == 1:
        return cast(type[Any] | UnionType, members[0])
    aggregate = members[0]
    for member in members[1:]:
        aggregate = cast(Any, aggregate) | cast(Any, member)
    return cast(type[Any] | UnionType, aggregate)


def _validated_tags(value: object, *, path: str) -> tuple[str, ...]:
    if isinstance(value, str | bytes) or not isinstance(value, Sequence):
        raise ConfigurationError(
            f"contract(path={path!r}): tags must be a sequence of strings"
        )
    tags: list[str] = []
    for index, tag in enumerate(cast(Sequence[object], value)):
        if not isinstance(tag, str) or not tag.strip():
            raise ConfigurationError(
                f"contract(path={path!r}): tags[{index}] must be a non-empty string"
            )
        tags.append(tag)
    return tuple(tags)


def _validate_path_template(path: str) -> None:
    remainder = _PATH_PARAMETER.sub("", path)
    if "{" in remainder or "}" in remainder:
        raise ConfigurationError(
            f"contract(path={path!r}): invalid path parameter syntax; use "
            "'{name}' or Starlette's '{name:converter}' form"
        )
