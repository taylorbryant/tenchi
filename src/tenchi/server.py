"""ASGI application assembly.

:func:`create_app` turns a route group and a context factory into a
Starlette application. Per request the server validates path parameters and
the JSON body against the contract, builds a fresh application context,
invokes the bound use case with keyword arguments, validates its declared
successful response, and serializes or safely passes through it.

Expected errors — ``AppError`` instances whose definition the contract
declares — map to their declared HTTP status. Everything else (validation
failures, undeclared ``AppError``, unexpected exceptions, unmatched routes)
is framework-owned and marked with the ``x-tenchi-error-source: framework``
response header, so clients and tests can always tell the two apart.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import UTC, datetime
from email.utils import format_datetime
from time import perf_counter
from types import MappingProxyType
from typing import Any, Literal, Never, cast, overload
from uuid import uuid4

from pydantic import ValidationError
from starlette import responses as _starlette_responses
from starlette import routing as _starlette_routing
from starlette import types as _starlette_types
from starlette.applications import Starlette
from starlette.datastructures import QueryParams
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route as StarletteRoute

from . import errors as tenchi_errors
from ._http_parameters import (
    render_response_header_value as _render_response_header_value,
)
from ._media_types import (
    MediaTypeError,
    is_json_media_type,
    is_text_media_type,
    media_type_matches,
    text_charset,
)
from ._request_numbers import NonFiniteInput, check_finite, check_json_numbers
from ._response_validation import response_schema_validator
from ._server_bindings import (
    BoundRoute,
    bind_response,
    contract_adapter,
    header_field_names,
    response_header_name_sets,
    sequence_query_fields,
)
from ._server_responses import (
    presented_response,
    response_from_payload,
    validated_payload,
    validated_response_headers,
)
from .contracts import Contract
from .errors import (
    ERROR_SOURCE_HEADER,
    REQUEST_ID_HEADER,
    AppError,
    ConfigurationError,
    ErrorDef,
    error_body,
)
from .execution import (
    UseCaseOutcome,
    _notify_use_case_observers,  # pyright: ignore[reportPrivateUsage]
    _UseCaseCall,  # pyright: ignore[reportPrivateUsage]
    open_context,
)
from .routes import (
    Route,
    RouteGroup,
    _runtime_route_priority,  # pyright: ignore[reportPrivateUsage]
    _validate_route_identities,  # pyright: ignore[reportPrivateUsage]
)
from .webhooks import (
    Webhook,
    WebhookRequest,
    _validate_verifier,  # pyright: ignore[reportPrivateUsage]
)

logger = logging.getLogger("tenchi.server")

ContextFactory = Callable[..., Any]
Lifespan = Callable[[], AbstractAsyncContextManager[Any]]

_UNSET = object()

_HTTP_METHOD_ORDER = {
    method: index
    for index, method in enumerate(
        ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
    )
}


class _TenchiRoute(StarletteRoute):
    """A Starlette route that reports every method matching the request path."""

    _peers: Sequence[_TenchiRoute] = ()

    def bind_peers(self, peers: Sequence[_TenchiRoute]) -> None:
        self._peers = peers

    async def handle(
        self,
        scope: _starlette_types.Scope,
        receive: _starlette_types.Receive,
        send: _starlette_types.Send,
    ) -> None:
        if self.methods and scope["method"] not in self.methods:
            allowed = {
                method
                for peer in self._peers
                if peer.matches(scope)[0] is not _starlette_routing.Match.NONE
                for method in (peer.methods or ())
            }
            ordered = sorted(
                allowed,
                key=lambda method: (_HTTP_METHOD_ORDER.get(method, 100), method),
            )
            headers = {"Allow": ", ".join(ordered)}
            if "app" in scope:
                raise HTTPException(status_code=405, headers=headers)
            response = _starlette_responses.PlainTextResponse(
                "Method Not Allowed", status_code=405, headers=headers
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


class _ResponseContractViolation(Exception):
    """Raised when a use-case result fails response validation.

    Raised (not returned) so it propagates through a request-scoped
    context manager's ``__aexit__`` — the request's transaction must roll
    back, exactly as for any other internal error, before the 500 is
    built.
    """


def _raise_response_contract_violation(
    contract: Contract[Any, Any],
    request_id: str,
    exc: BaseException,
) -> Never:
    logger.exception(
        "Response from %s does not match its declared successful response "
        "[request_id=%s]",
        contract.name,
        request_id,
    )
    raise _ResponseContractViolation from exc


class _BodyTooLarge(Exception):
    """The request body exceeded the route's byte ceiling."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"request body exceeds {limit} bytes")
        self.limit = limit


DEFAULT_MAX_REQUEST_BYTES = 1_048_576  # 1 MiB
"""App-wide request body ceiling unless ``create_app(max_request_bytes=...)``
or a contract's ``max_request_bytes`` says otherwise."""


@dataclass(frozen=True, slots=True)
class RequestInfo:
    """What a hook may inspect about the incoming request.

    ``headers`` is read-only and its keys are lowercased HTTP names
    (``x-api-key``). ``contract`` is the matched contract, so hooks can exempt
    routes via contract metadata such as ``public``.
    """

    method: str
    path: str
    headers: Mapping[str, str]
    contract: Contract[Any, Any]
    request_id: str
    """Correlation id: the inbound ``x-request-id`` or a generated one.
    Echoed on every response header and in error envelopes."""


Hook = Callable[[RequestInfo, Any], Any]
"""An application hook: ``(request_info, context) -> None | new_context``.

Hooks run in order after the context is created and before inputs are
validated. A hook authenticates or rejects at the HTTP boundary: raise
:class:`~tenchi.errors.AppError` to reject (declare the error on contracts,
typically via ``route_group(..., errors=...)``), or return a new context —
usually ``dataclasses.replace(context, user=...)`` — to attach identity.
Returning ``None`` keeps the current context. Hooks may be sync or async.
"""


@dataclass(frozen=True, slots=True)
class RequestOutcome:
    """The finalized boundary outcome delivered to observers.

    ``completed_at`` is captured when the response boundary finishes, before
    observer delivery.
    """

    request: RequestInfo
    status_code: int
    duration_seconds: float
    error_source: Literal["app", "framework"] | None
    completed_at: datetime = dataclass_field(default_factory=lambda: datetime.now(UTC))


OutcomeObserver = Callable[[RequestOutcome], Any]
"""A sync or async observer of matched Tenchi route outcomes.

Observers run in declaration order after the request context closes and the
response is finalized. Their failures are logged and isolated from both later
observers and the client response. Keep them fast; use ASGI middleware when
work must span response-body streaming or unmatched routes.
"""


class _LifespanState:
    """Holds the value yielded by the app lifespan while it is running."""

    __slots__ = ("value",)

    def __init__(self) -> None:
        self.value: Any = _UNSET


@overload
def create_app(
    *,
    routes: RouteGroup,
    context_factory: Callable[[], object],
    lifespan: Callable[[], AbstractAsyncContextManager[object]] | None = None,
    hooks: Sequence[Hook] = (),
    webhooks: Sequence[Webhook] = (),
    middleware: Sequence[Middleware] = (),
    observers: Sequence[OutcomeObserver] = (),
    use_case_observers: Sequence[Callable[[UseCaseOutcome], Any]] = (),
    max_request_bytes: int | None = DEFAULT_MAX_REQUEST_BYTES,
) -> Starlette: ...


@overload
def create_app[StateT](
    *,
    routes: RouteGroup,
    context_factory: Callable[[StateT], object],
    lifespan: Callable[[], AbstractAsyncContextManager[StateT]],
    hooks: Sequence[Hook] = (),
    webhooks: Sequence[Webhook] = (),
    middleware: Sequence[Middleware] = (),
    observers: Sequence[OutcomeObserver] = (),
    use_case_observers: Sequence[Callable[[UseCaseOutcome], Any]] = (),
    max_request_bytes: int | None = DEFAULT_MAX_REQUEST_BYTES,
) -> Starlette: ...


def create_app(
    *,
    routes: RouteGroup,
    context_factory: ContextFactory,
    lifespan: Lifespan | None = None,
    hooks: Sequence[Hook] = (),
    webhooks: Sequence[Webhook] = (),
    middleware: Sequence[Middleware] = (),
    observers: Sequence[OutcomeObserver] = (),
    use_case_observers: Sequence[Callable[[UseCaseOutcome], Any]] = (),
    max_request_bytes: int | None = DEFAULT_MAX_REQUEST_BYTES,
) -> Starlette:
    """Build an ASGI application from bound routes and a context factory.

    ``context_factory`` is called once per request, so the context it
    returns is request-scoped. It may also return an async context
    manager (typically an ``@asynccontextmanager`` function) — then it is
    entered at request start and exited at request end, and a hook or
    use-case exception flows through ``__aexit__`` before being mapped to
    a response, so ``async with connection.transaction():``-style
    commit-on-success / rollback-on-error resources compose naturally.

    ``lifespan`` owns process-scoped resources: an async context manager
    factory entered at startup and exited at shutdown. Whatever it yields —
    a connection, a repository, a dataclass of ports — is passed to
    ``context_factory`` on every request when the factory accepts one
    argument. A zero-argument factory may still be combined with a lifespan
    that only opens and closes module-scoped resources.

    ``hooks`` run on every request after the context is created and before
    inputs are validated; see :data:`Hook`. Authentication belongs here;
    business authorization belongs in use cases.

    ``webhooks`` bind selected contracts to exact-body signature verifiers.
    Each verifier runs after ordinary hooks and request size/media checks, but
    before any Pydantic input validation or the use case. A binding follows
    its contract through route-group prefixes and group-level error
    declarations.

    ``middleware`` is passed straight to Starlette — the seam for CORS,
    compression, and other ASGI concerns::

        from starlette.middleware import Middleware
        from starlette.middleware.cors import CORSMiddleware

        create_app(..., middleware=[Middleware(CORSMiddleware,
                                               allow_origins=["https://app.example.com"])])

    ``observers`` receive a :class:`RequestOutcome` for every matched Tenchi
    route after its request scope has closed. Sync and async observers run in
    order; failures are logged and do not alter the response.

    ``use_case_observers`` receive a
    :class:`~tenchi.execution.UseCaseOutcome` after the request scope closes,
    but only when the matched use case was invoked. The same observer contract
    is accepted by :func:`tenchi.execution.execute`.

    ``max_request_bytes`` caps request body size app-wide (default 1
    MiB); bodies over the cap are rejected with the framework's 413
    before validation. A contract's own ``max_request_bytes`` overrides
    the app default per route; pass ``None`` here to disable the app
    default entirely (per-contract ceilings still apply).
    """
    _validate_body_limit(max_request_bytes)
    takes_state = _context_factory_takes_state(context_factory)
    if lifespan is not None:
        _require_call_shape(
            lifespan,
            positional_arguments=0,
            label="create_app: lifespan",
            expectation="accept zero arguments",
        )
    hook_chain = tuple(hooks)
    for index, hook in enumerate(hook_chain):
        _require_call_shape(
            hook,
            positional_arguments=2,
            label=f"create_app: hook[{index}]",
            expectation="accept two positional arguments (request_info, context)",
        )
    webhook_bindings = _validated_webhooks(routes, webhooks)
    observer_chain = tuple(observers)
    for index, observer in enumerate(observer_chain):
        _require_call_shape(
            observer,
            positional_arguments=1,
            label=f"create_app: observer[{index}]",
            expectation="accept one positional RequestOutcome argument",
        )
    use_case_observer_chain = tuple(use_case_observers)
    for index, observer in enumerate(use_case_observer_chain):
        _require_call_shape(
            observer,
            positional_arguments=1,
            label=f"create_app: use_case_observers[{index}]",
            expectation="accept one positional UseCaseOutcome argument",
        )
    if takes_state and lifespan is None:
        raise ConfigurationError(
            "create_app: context_factory accepts a lifespan state argument "
            "but no lifespan= was provided"
        )
    state = _LifespanState()
    starlette_routes: list[tuple[Route, _TenchiRoute]] = []
    _validate_route_identities(routes, label="create_app")

    for item in routes:
        params_adapter = contract_adapter(item.contract, "params")
        query_adapter = contract_adapter(item.contract, "query")
        headers_adapter = contract_adapter(item.contract, "headers")
        request_adapter = contract_adapter(item.contract, "request")
        response_adapter = (
            None
            if item.contract.responses
            else contract_adapter(item.contract, "response")
        )
        response_headers_adapter = (
            None
            if item.contract.responses
            else contract_adapter(item.contract, "response_headers")
        )
        response_header_names, required_response_headers = response_header_name_sets(
            item.contract, response_headers_adapter
        )
        bound = BoundRoute(
            route=item,
            params_adapter=params_adapter,
            query_adapter=query_adapter,
            headers_adapter=headers_adapter,
            request_adapter=request_adapter,
            response_adapter=response_adapter,
            response_validator=(
                response_schema_validator(
                    response_adapter, label=f"route {item.contract.name!r}"
                )
                if is_json_media_type(item.contract.response_media_type)
                else None
            ),
            response_headers_adapter=response_headers_adapter,
            response_header_names=response_header_names,
            required_response_headers=required_response_headers,
            query_sequence_fields=sequence_query_fields(query_adapter),
            header_fields=header_field_names(headers_adapter),
            body_limit=(
                item.contract.max_request_bytes
                if item.contract.max_request_bytes is not None
                else max_request_bytes
            ),
            lifecycle_headers=_lifecycle_headers(item.contract),
            responses=tuple(
                bind_response(item.contract, definition)
                for definition in item.contract.responses
            ),
            webhook=webhook_bindings.get(id(item)),
        )
        try:
            starlette_route = _TenchiRoute(
                item.contract.path,
                _make_endpoint(
                    bound,
                    context_factory,
                    takes_state,
                    state,
                    hook_chain,
                    observer_chain,
                    use_case_observer_chain,
                ),
                methods=[item.contract.method],
                name=None,
            )
        except (AssertionError, ValueError) as exc:
            raise ConfigurationError(
                f"create_app: route {item.contract.name!r} has invalid path "
                f"{item.contract.path!r}: {exc}"
            ) from exc
        starlette_routes.append((item, starlette_route))

    starlette_routes.sort(key=lambda pair: _runtime_route_priority(pair[0]))
    runtime_routes = tuple(item[1] for item in starlette_routes)
    for runtime_route in runtime_routes:
        runtime_route.bind_peers(runtime_routes)

    application = Starlette(
        routes=runtime_routes,
        middleware=list(middleware),
        lifespan=_starlette_lifespan(lifespan, state) if lifespan else None,
        exception_handlers={
            HTTPException: _handle_http_exception,
            Exception: _handle_unexpected_exception,
        },
    )
    # Contract paths are exact. Starlette's implicit slash redirects bypass
    # Tenchi's error envelope and request-id boundary, so unmatched variants
    # must flow through the normal framework-owned 404 handler instead.
    application.router.redirect_slashes = False
    return application


def _context_factory_takes_state(context_factory: ContextFactory) -> bool:
    signature = _callable_signature(
        context_factory, label="create_app: context_factory"
    )
    try:
        signature.bind()
    except TypeError:
        pass
    else:
        return False

    try:
        signature.bind(object())
    except TypeError as exc:
        raise ConfigurationError(
            "create_app: context_factory must accept zero arguments or a single "
            f"positional lifespan state argument: {exc}"
        ) from exc
    return True


def _validate_body_limit(value: object) -> None:
    if value is None:
        return
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ConfigurationError(
            "create_app: max_request_bytes must be positive (a non-bool int, or "
            f"None to disable the app-wide cap), got {value!r}"
        )


def _validated_webhooks(
    routes: RouteGroup,
    values: Sequence[Webhook],
) -> dict[int, Webhook]:
    route_targets: dict[int, list[Route]] = {}
    for item in routes:
        key = id(item.contract._binding_key)  # pyright: ignore[reportPrivateUsage]
        route_targets.setdefault(key, []).append(item)

    bindings: dict[int, Webhook] = {}
    for index, value in enumerate(values):
        if not isinstance(value, Webhook):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise ConfigurationError(
                f"create_app: webhooks[{index}] must be a Webhook, got "
                f"{type(value).__name__}"
            )
        key = id(value.contract._binding_key)  # pyright: ignore[reportPrivateUsage]
        targets = route_targets.get(key)
        if targets is None:
            raise ConfigurationError(
                f"create_app: webhook contract {value.contract.name!r} is not "
                "present in routes"
            )
        for target in targets:
            target_id = id(target)
            name = target.contract.name
            if target_id in bindings:
                raise ConfigurationError(
                    f"create_app: duplicate webhook binding for contract {name!r}"
                )
            if target.contract.request is None:
                raise ConfigurationError(
                    f"create_app: webhook contract {name!r} must declare a request body"
                )
            if not target.contract.webhook:
                raise ConfigurationError(
                    f"create_app: webhook contract {name!r} must declare webhook=True"
                )
            _validate_verifier(name, value.verifier)
            bindings[target_id] = value
    missing = [
        item.contract.name
        for item in routes
        if item.contract.webhook and id(item) not in bindings
    ]
    if missing:
        raise ConfigurationError(
            "create_app: webhook contracts require verifier bindings; missing "
            f"{missing!r}"
        )
    return bindings


def _callable_signature(value: object, *, label: str) -> inspect.Signature:
    try:
        return inspect.signature(cast(Callable[..., object], value))
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"{label} has no inspectable signature: {exc}"
        ) from exc


def _require_call_shape(
    value: object,
    *,
    positional_arguments: int,
    label: str,
    expectation: str,
) -> None:
    signature = _callable_signature(value, label=label)
    try:
        signature.bind(*(object() for _ in range(positional_arguments)))
    except TypeError as exc:
        raise ConfigurationError(f"{label} must {expectation}: {exc}") from exc


def _starlette_lifespan(
    lifespan: Lifespan, state: _LifespanState
) -> Callable[[Starlette], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def run(_: Starlette) -> AsyncGenerator[None]:
        async with lifespan() as value:
            state.value = value
            try:
                yield
            finally:
                state.value = _UNSET

    return run


def _request_id(request: Request) -> str:
    """The inbound safe ``x-request-id`` when reasonable, else a generated id."""
    inbound = request.headers.get(REQUEST_ID_HEADER, "")
    if 0 < len(inbound) <= 200:
        try:
            return _render_response_header_value(
                REQUEST_ID_HEADER,
                inbound,
                label="request",
            )
        except ValueError:
            pass
    return uuid4().hex


def _header_dict(request: Request) -> dict[str, str]:
    """Request headers keyed by lowercased HTTP name; repeats keep the last."""
    return {key.lower(): value for key, value in request.headers.items()}


def _header_values(request: Request) -> dict[str, tuple[str, ...]]:
    """All request-header values keyed by lowercased HTTP name."""
    values: dict[str, list[str]] = {}
    for raw_name, raw_value in request.headers.raw:
        name = raw_name.decode("latin-1").lower()
        values.setdefault(name, []).append(raw_value.decode("latin-1"))
    return {name: tuple(items) for name, items in values.items()}


def _header_fields(request: Request, fields: tuple[str, ...]) -> dict[str, str]:
    """Select declared headers under their exact Pydantic validation names.

    Header lookup is case-insensitive, and underscores in Python-style names
    map to hyphens on the wire. Keeping the exact declared key lets aliases
    such as ``Field(alias="X-API-Key")`` validate correctly.
    """
    selected: dict[str, str] = {}
    for field in fields:
        values = request.headers.getlist(field.replace("_", "-"))
        if values:
            selected[field] = values[-1]
    return selected


def _lifecycle_headers(
    contract: Contract[Any, Any],
) -> tuple[tuple[str, str], ...]:
    """Static response headers a contract's lifecycle metadata implies."""
    headers: list[tuple[str, str]] = []
    if isinstance(contract.deprecated, datetime):
        # RFC 9745: a structured-field Date of when deprecation applied.
        headers.append(("deprecation", f"@{int(contract.deprecated.timestamp())}"))
    elif contract.deprecated:
        headers.append(("deprecation", "true"))  # pre-RFC legacy form
    if contract.sunset is not None:
        as_utc = contract.sunset.astimezone(UTC)
        headers.append(("sunset", format_datetime(as_utc, usegmt=True)))
    return tuple(headers)


def _declared_content_length(value: str | None) -> int | None:
    """Parse a Content-Length declaration defensively.

    ``isdecimal`` + ``isascii`` rejects Unicode digit lookalikes that
    ``int()`` refuses, and the length cap avoids CPython's int-digit
    limit — a malformed declaration must fall back to counted-stream
    enforcement, never crash into a 500.
    """
    if value is None or len(value) > 19 or not value.isascii():
        return None
    if not value.isdecimal():
        return None
    return int(value)


async def _read_body(request: Request, limit: int | None) -> bytes:
    """Read the request body, enforcing the route's byte ceiling.

    The declared ``Content-Length`` is checked first so oversized
    uploads are refused without reading them; the stream is counted as
    well because the declaration may be absent (chunked) or dishonest.
    """
    if limit is None:
        return await request.body()

    declared = _declared_content_length(request.headers.get("content-length"))
    if declared is not None and declared > limit:
        raise _BodyTooLarge(limit)

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise _BodyTooLarge(limit)
        chunks.append(chunk)
    return b"".join(chunks)


def _query_dict(
    query_params: QueryParams, sequence_fields: frozenset[str]
) -> dict[str, str | list[str]]:
    """Collapse a query multi-dict: single values stay scalar, repeats list.

    Keys the query model declares as sequences are always lists, so
    ``?tags=a`` validates against ``tags: list[str]`` the same way
    ``?tags=a&tags=b`` does.
    """
    raw: dict[str, str | list[str]] = {}
    for key, value in query_params.multi_items():
        existing = raw.get(key)
        if existing is None:
            raw[key] = [value] if key in sequence_fields else value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            raw[key] = [existing, value]
    return raw


async def _notify_observers(
    observers: tuple[OutcomeObserver, ...], outcome: RequestOutcome
) -> None:
    for index, observer in enumerate(observers):
        try:
            result = observer(outcome)
            if inspect.isawaitable(result):
                await result
        except Exception:
            logger.exception(
                "Outcome observer[%d] failed for %s [request_id=%s]",
                index,
                outcome.request.contract.name,
                outcome.request.request_id,
            )


def _make_endpoint(
    bound: BoundRoute,
    context_factory: ContextFactory,
    takes_state: bool,
    state: _LifespanState,
    hooks: tuple[Hook, ...],
    observers: tuple[OutcomeObserver, ...],
    use_case_observers: tuple[Callable[[UseCaseOutcome], Any], ...],
) -> Callable[[Request], Awaitable[Response]]:
    contract = bound.route.contract
    use_case = bound.route.use_case

    def build_context() -> Any:
        if not takes_state:
            return context_factory()
        if state.value is _UNSET:
            raise RuntimeError(
                f"{contract.name}: context_factory expects lifespan state, "
                "but the lifespan has not run. Serve the app with lifespan "
                "support (uvicorn does this by default; in tests wrap the "
                "app in asgi-lifespan's LifespanManager)."
            )
        return context_factory(state.value)

    async def dispatch(
        request: Request,
        context: Any,
        request_info: RequestInfo,
        use_case_call: _UseCaseCall | None,
    ) -> Response:
        """Run hooks, validation, and the use case for one request.

        ``AppError`` and unexpected exceptions propagate to the caller so
        they pass through a request-scoped context manager's ``__aexit__``
        (rolling back a transaction) before being mapped to a response.
        Validation failures return early: no application work has run, so
        a request-scoped context exits cleanly.
        """
        # Hooks run before input validation, so an authentication
        # rejection wins over a validation error.
        if hooks:
            for hook in hooks:
                outcome = hook(request_info, context)
                if inspect.isawaitable(outcome):
                    outcome = await outcome
                if outcome is not None:
                    context = outcome

        kwargs: dict[str, Any] = {"context": context}
        request_id = request_info.request_id
        body: bytes | None = None
        actual_media_type: str | None = None
        if bound.webhook is not None:
            # A signed webhook is an authentication boundary. After the
            # cheap media-type and size guards, verify its exact bytes
            # before any Pydantic adapter can disclose input details.
            assert bound.request_adapter is not None
            actual_media_type = request.headers.get("content-type")
            if not media_type_matches(
                declared=contract.request_media_type,
                actual=actual_media_type,
            ):
                return _framework_error_response(
                    tenchi_errors.unsupported_media_type,
                    details={
                        "expected": contract.request_media_type,
                        "actual": actual_media_type,
                    },
                    request_id=request_id,
                )
            try:
                body = await _read_body(request, bound.body_limit)
            except _BodyTooLarge as exc:
                return _framework_error_response(
                    tenchi_errors.request_too_large,
                    details={"limit_bytes": exc.limit},
                    request_id=request_id,
                )
            # Verifier failures are application failures, even when they use
            # Pydantic or decode text internally. Let them unwind the context
            # before error mapping instead of reporting request-field details.
            verification = bound.webhook.verifier(
                WebhookRequest(
                    body=body,
                    headers=request_info.headers,
                    header_values=MappingProxyType(_header_values(request)),
                    contract=contract,
                    request_id=request_id,
                ),
                context,
            )
            if inspect.isawaitable(verification):
                verification = await verification
            if verification is not None:
                context = verification
                kwargs["context"] = context
        try:
            if bound.params_adapter is not None:
                kwargs["params"] = bound.params_adapter.validate_python(
                    request.path_params
                )
            if bound.query_adapter is not None:
                kwargs["query"] = bound.query_adapter.validate_python(
                    _query_dict(request.query_params, bound.query_sequence_fields)
                )
            if bound.headers_adapter is not None:
                kwargs["headers"] = bound.headers_adapter.validate_python(
                    _header_fields(request, bound.header_fields)
                )
            if bound.request_adapter is not None:
                if body is None:
                    actual_media_type = request.headers.get("content-type")
                    if not media_type_matches(
                        declared=contract.request_media_type,
                        actual=actual_media_type,
                    ):
                        return _framework_error_response(
                            tenchi_errors.unsupported_media_type,
                            details={
                                "expected": contract.request_media_type,
                                "actual": actual_media_type,
                            },
                            request_id=request_id,
                        )
                    body = await _read_body(request, bound.body_limit)
                if is_json_media_type(contract.request_media_type):
                    check_json_numbers(body)
                    kwargs["request"] = bound.request_adapter.validate_json(body)
                elif is_text_media_type(contract.request_media_type):
                    assert actual_media_type is not None
                    try:
                        charset = text_charset(actual_media_type)
                        text = body.decode(charset)
                    except (LookupError, MediaTypeError):
                        return _framework_error_response(
                            tenchi_errors.unsupported_media_type,
                            details={
                                "expected": contract.request_media_type,
                                "actual": actual_media_type,
                            },
                            request_id=request_id,
                        )
                    kwargs["request"] = bound.request_adapter.validate_python(text)
                else:
                    kwargs["request"] = bound.request_adapter.validate_python(body)
            for slot, value in kwargs.items():
                if slot != "context":
                    check_finite(value)
        except NonFiniteInput as exc:
            return _framework_error_response(
                tenchi_errors.validation_error,
                details=[{"type": "finite_number", "msg": str(exc)}],
                request_id=request_id,
            )
        except ValidationError as exc:
            # include_context=False: a custom validator's ctx holds the
            # live exception object, which is not JSON-serializable.
            return _framework_error_response(
                tenchi_errors.validation_error,
                details=exc.errors(
                    include_url=False, include_input=False, include_context=False
                ),
                request_id=request_id,
            )
        except UnicodeDecodeError:
            return _framework_error_response(
                tenchi_errors.validation_error,
                details=[
                    {"msg": "Request body is not valid for its declared text charset"}
                ],
                request_id=request_id,
            )
        except _BodyTooLarge as exc:
            # Like a validation failure: no application work has run, so
            # a request-scoped context exits cleanly.
            return _framework_error_response(
                tenchi_errors.request_too_large,
                details={"limit_bytes": exc.limit},
                request_id=request_id,
            )

        result = (
            await use_case(**kwargs)
            if use_case_call is None
            else await use_case_call.invoke(**kwargs)
        )
        if bound.responses:
            presenter = bound.route.presenter
            assert presenter is not None
            try:
                presented = presenter(result)
            except AppError:
                raise
            except Exception as exc:
                _raise_response_contract_violation(contract, request_id, exc)
            try:
                return presented_response(
                    bound,
                    presented,
                    request_id=request_id,
                )
            except Exception as exc:
                _raise_response_contract_violation(contract, request_id, exc)

        try:
            validated, payload = validated_payload(
                bound.response_adapter,
                result,
                media_type=contract.response_media_type,
                schema_validator=bound.response_validator,
            )
        except Exception as exc:
            _raise_response_contract_violation(contract, request_id, exc)
        response_headers: dict[str, str] = {REQUEST_ID_HEADER: request_id}
        if bound.response_headers_adapter is not None:
            projector = bound.route.response_headers
            assert projector is not None
            try:
                projected_headers = projector(validated)
            except AppError:
                raise
            except Exception as exc:
                _raise_response_contract_violation(contract, request_id, exc)
            try:
                response_headers.update(
                    validated_response_headers(
                        bound.response_headers_adapter,
                        bound.response_header_names,
                        bound.required_response_headers,
                        projected_headers,
                        label=f"route {contract.name!r}",
                    )
                )
            except Exception as exc:
                _raise_response_contract_violation(contract, request_id, exc)
        try:
            return response_from_payload(
                payload,
                status=contract.status,
                media_type=contract.response_media_type,
                headers=response_headers,
            )
        except Exception as exc:
            _raise_response_contract_violation(contract, request_id, exc)

    async def endpoint(request: Request) -> Response:
        started = perf_counter()
        request_id = _request_id(request)
        request_info = RequestInfo(
            method=request.method,
            path=request.url.path,
            headers=MappingProxyType(_header_dict(request)),
            contract=contract,
            request_id=request_id,
        )
        use_case_call = (
            _UseCaseCall(use_case, entrypoint="http") if use_case_observers else None
        )
        try:
            response = await respond(request, request_info, use_case_call)
        finally:
            request_duration = perf_counter() - started
            request_completed_at = datetime.now(UTC)
            if use_case_call is not None:
                await _notify_use_case_observers(
                    use_case_observers,
                    use_case_call,
                )
        # Lifecycle headers accompany every response from this route —
        # success and error alike — so deprecation is visible however
        # the call went.
        for key, value in bound.lifecycle_headers:
            response.headers[key] = value
        await _notify_observers(
            observers,
            RequestOutcome(
                request=request_info,
                status_code=response.status_code,
                duration_seconds=request_duration,
                error_source=cast(
                    Literal["app", "framework"] | None,
                    response.headers.get(ERROR_SOURCE_HEADER),
                ),
                completed_at=request_completed_at,
            ),
        )
        return response

    async def respond(
        request: Request,
        request_info: RequestInfo,
        use_case_call: _UseCaseCall | None,
    ) -> Response:
        request_id = request_info.request_id

        async def run_scope() -> Response:
            async with open_context(build_context) as context:
                return await dispatch(
                    request,
                    context,
                    request_info,
                    use_case_call,
                )

        def request_timeout_response() -> Response:
            logger.warning(
                "Request deadline expired handling %s after %s seconds [request_id=%s]",
                contract.name,
                contract.timeout,
                request_id,
            )
            return _framework_error_response(
                tenchi_errors.request_timeout,
                details={"timeout_seconds": contract.timeout},
                request_id=request_id,
            )

        try:
            # open_context handles plain values, async factories, and
            # request-scoped context managers (a use-case or hook
            # exception flows through __aexit__ — rolling back a
            # transaction — before being mapped below). Scoping matches
            # tenchi.execution.execute exactly; ordering deliberately
            # does not: HTTP opens the scope first because hooks need a
            # context before validation, so a validation failure here
            # exits the scope cleanly, while execute() validates before
            # any scope exists.
            if contract.timeout is None:
                return await run_scope()
            deadline = asyncio.timeout(contract.timeout)
            try:
                async with deadline:
                    response = await run_scope()
            except TimeoutError:
                if not deadline.expired():
                    raise
                return request_timeout_response()
            # A use case or request-scope context manager can catch the
            # cancellation asyncio.timeout injects. The deadline still owns
            # the final boundary result: never let late work turn into a
            # successful HTTP response merely by suppressing cancellation.
            if deadline.expired():
                return request_timeout_response()
            return response
        except AppError as exc:
            if contract.declares_error(exc.definition):
                return _app_error_response(exc, request_id=request_id)
            logger.exception(
                "Undeclared AppError %r raised handling %s; declare it on "
                "the contract's errors (or route_group(errors=...)) to "
                "expose it [request_id=%s]",
                exc.code,
                contract.name,
                request_id,
            )
            return _framework_error_response(
                tenchi_errors.internal_server_error, request_id=request_id
            )
        except _ResponseContractViolation:
            # Already logged where it was detected; the raise existed only
            # to route the failure through the request scope's __aexit__.
            return _framework_error_response(
                tenchi_errors.internal_server_error, request_id=request_id
            )
        except ClientDisconnect:
            # The client went away mid-request (commonly an abandoned
            # upload). Nothing to deliver and nobody to deliver it to —
            # this is routine traffic, not an application error, so no
            # error-level log. 499 is the conventional code for it; the
            # response is never actually sent.
            logger.info(
                "Client disconnected during %s [request_id=%s]",
                contract.name,
                request_id,
            )
            return Response(status_code=499)
        except Exception:
            logger.exception(
                "Unhandled exception in %s [request_id=%s]",
                contract.name,
                request_id,
            )
            return _framework_error_response(
                tenchi_errors.internal_server_error, request_id=request_id
            )

    return endpoint


def _app_error_response(exc: AppError, *, request_id: str) -> JSONResponse:
    return JSONResponse(
        error_body(
            code=exc.code,
            message=exc.message,
            details=exc.details,
            request_id=request_id,
        ),
        status_code=exc.status,
        headers={
            **exc.headers,
            ERROR_SOURCE_HEADER: "app",
            REQUEST_ID_HEADER: request_id,
        },
    )


def _framework_error_response(
    definition: ErrorDef,
    *,
    details: Any = None,
    request_id: str | None = None,
    extra_headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    headers = {**(extra_headers or {}), ERROR_SOURCE_HEADER: "framework"}
    if request_id is not None:
        headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        error_body(
            code=definition.code,
            message=definition.message,
            details=details,
            request_id=request_id,
        ),
        status_code=definition.status,
        headers=headers,
    )


def _handle_http_exception(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)
    request_id = _request_id(request)
    # Preserve headers the exception carries (Starlette's 405 sets Allow;
    # middleware may set WWW-Authenticate); framework headers win.
    extra = dict(exc.headers or {})
    if exc.status_code == 404:
        return _framework_error_response(
            tenchi_errors.not_found, request_id=request_id, extra_headers=extra
        )
    if exc.status_code == 405:
        return _framework_error_response(
            tenchi_errors.method_not_allowed,
            request_id=request_id,
            extra_headers=extra,
        )
    return JSONResponse(
        error_body(
            code=f"HTTP_{exc.status_code}",
            message=exc.detail,
            request_id=request_id,
        ),
        status_code=exc.status_code,
        headers={
            **extra,
            ERROR_SOURCE_HEADER: "framework",
            REQUEST_ID_HEADER: request_id,
        },
    )


def _handle_unexpected_exception(request: Request, exc: Exception) -> Response:
    request_id = _request_id(request)
    logger.exception(
        "Unhandled exception outside route dispatch [request_id=%s]", request_id
    )
    return _framework_error_response(
        tenchi_errors.internal_server_error, request_id=request_id
    )
