"""Explicit outbound retries and attempt-level observability."""

import asyncio

import httpx
import pytest
from pydantic import BaseModel

from tenchi.client import (
    Client,
    ClientAttemptOutcome,
    ClientOutcome,
    UnexpectedResponseError,
)
from tenchi.contracts import contract
from tenchi.errors import AppError, ConfigurationError, ErrorDef
from tenchi.retries import RetryPolicy, RetryTimeoutError, retry_policy


class Item(BaseModel):
    name: str


temporarily_unavailable = ErrorDef(
    code="TEMPORARILY_UNAVAILABLE",
    status=503,
    message="Temporarily unavailable",
    headers=("Retry-After",),
)

get_item = contract(
    method="GET",
    path="/items/1",
    response=Item,
    errors=(temporarily_unavailable,),
)
create_item = contract(
    method="POST",
    path="/items",
    request=Item,
    response=Item,
)


@pytest.mark.parametrize("declared_header", [True, False])
async def test_retries_declared_errors_and_respects_retry_after(
    declared_header: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = 0
    sleeps: list[float] = []
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests < 3:
            return httpx.Response(
                503,
                json={
                    "code": temporarily_unavailable.code,
                    "message": temporarily_unavailable.message,
                },
                headers={
                    "content-type": "application/json",
                    "x-tenchi-error-source": "app",
                    "retry-after": "2",
                },
            )
        return httpx.Response(200, json={"name": "milk"})

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("tenchi.client.asyncio.sleep", fake_sleep)
    async with Client(
        transport=httpx.MockTransport(respond),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        result = await client.call(
            get_item
            if declared_header
            else contract(
                method="GET",
                path="/items/1",
                response=Item,
                errors=(
                    ErrorDef(
                        code=temporarily_unavailable.code,
                        status=503,
                        message=temporarily_unavailable.message,
                    ),
                ),
            ),
            retry=retry_policy(
                retry_on=(temporarily_unavailable.code,),
                base_delay_seconds=0,
                max_delay_seconds=2,
                jitter=0,
            ),
        )

    assert result == Item(name="milk")
    assert sleeps == [2.0, 2.0]
    assert [item.status for item in attempts] == [
        "app_error",
        "app_error",
        "succeeded",
    ]
    assert [item.will_retry for item in attempts] == [True, True, False]
    assert [item.retry_delay_seconds for item in attempts] == [2.0, 2.0, None]
    assert len(outcomes) == 1
    assert outcomes[0].status == "succeeded"
    assert outcomes[0].attempts == 3
    assert outcomes[0].status_code == 200


@pytest.mark.parametrize("selection", ["app_code", "app_status", "raw_status"])
@pytest.mark.parametrize(
    ("retry_after", "max_delay", "budget"),
    [
        ("30", 5, None),
        ("1", 0, None),
        ("9" * 309, 5, None),
        ("9" * 5000, 5, None),
        ("Fri, 31 Dec 9999 23:59:59 GMT", 5, None),
        ("2", 5, 1.0),
    ],
)
async def test_retry_after_that_cannot_fit_stops_without_retrying_early(
    monkeypatch: pytest.MonkeyPatch,
    selection: str,
    retry_after: str,
    max_delay: float,
    budget: float | None,
) -> None:
    requests = 0
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    raw = selection == "raw_status"
    status_code = 429 if raw else 503

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if raw:
            return httpx.Response(
                status_code, text="slow down", headers={"retry-after": retry_after}
            )
        return httpx.Response(
            status_code,
            json={"code": temporarily_unavailable.code, "message": "Try later"},
            headers={"x-tenchi-error-source": "app", "retry-after": retry_after},
        )

    async def unexpected_sleep(delay: float) -> None:
        raise AssertionError("a server wait outside the policy must not be shortened")

    monkeypatch.setattr("tenchi.client.asyncio.sleep", unexpected_sleep)
    async with Client(
        transport=httpx.MockTransport(respond),
        attempt_observers=(attempts.append,),
        observers=(outcomes.append,),
    ) as client:
        with pytest.raises(UnexpectedResponseError if raw else AppError):
            await client.call(
                get_item,
                retry=retry_policy(
                    retry_on=(temporarily_unavailable.code,)
                    if selection == "app_code"
                    else (),
                    retry_on_statuses=(status_code,) if selection != "app_code" else (),
                    base_delay_seconds=0,
                    max_delay_seconds=max_delay,
                    total_timeout_seconds=budget,
                    jitter=0,
                ),
            )

    assert requests == 1
    assert len(attempts) == len(outcomes) == 1
    assert attempts[0].will_retry is False
    assert attempts[0].retry_delay_seconds is None
    assert (
        attempts[0].status
        == outcomes[0].status
        == ("unexpected_response" if raw else "app_error")
    )
    assert outcomes[0].status_code == status_code
    assert outcomes[0].attempts == 1


@pytest.mark.parametrize(
    ("retry_after", "base_delay", "max_delay", "expected_delay"),
    [
        ("2", 0, 5, 2),
        ("1", 2, 5, 2),
        ("1.5", 0.25, 1, 0.25),
        ("1e3", 0.25, 1, 0.25),
        ("+2", 0.25, 1, 0.25),
        ("-1", 0.25, 1, 0.25),
        ("nan", 0.25, 1, 0.25),
        ("inf", 0.25, 1, 0.25),
        ("not-a-date", 0.25, 1, 0.25),
        ("Sun, 06 Nov 1994 08:49:37 GMT", 0.25, 1, 0.25),
    ],
)
async def test_retry_after_is_validated_and_bounded(
    monkeypatch: pytest.MonkeyPatch,
    retry_after: str,
    base_delay: float,
    max_delay: float,
    expected_delay: float,
) -> None:
    requests = 0
    sleeps: list[float] = []
    attempts: list[ClientAttemptOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            return httpx.Response(
                503,
                json={
                    "code": temporarily_unavailable.code,
                    "message": temporarily_unavailable.message,
                },
                headers={
                    "content-type": "application/json",
                    "x-tenchi-error-source": "app",
                    "retry-after": retry_after,
                },
            )
        return httpx.Response(200, json={"name": "milk"})

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("tenchi.client.asyncio.sleep", fake_sleep)
    async with Client(
        transport=httpx.MockTransport(respond),
        attempt_observers=(attempts.append,),
    ) as client:
        result = await client.call(
            get_item,
            retry=retry_policy(
                retry_on=(temporarily_unavailable.code,),
                base_delay_seconds=base_delay,
                max_delay_seconds=max_delay,
                jitter=0,
            ),
        )

    assert result == Item(name="milk")
    assert sleeps == [expected_delay]
    assert [item.retry_delay_seconds for item in attempts] == [
        expected_delay,
        None,
    ]


async def test_retry_after_uses_the_remaining_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleep = asyncio.sleep
    requests = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        await sleep(0.02)
        return httpx.Response(429, text="slow down", headers={"Retry-After": "1"})

    async def unexpected_backoff(delay: float) -> None:
        raise AssertionError("the request has already consumed part of the budget")

    monkeypatch.setattr("tenchi.client.asyncio.sleep", unexpected_backoff)
    async with Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(UnexpectedResponseError):
            await client.call(
                get_item,
                retry=retry_policy(
                    retry_on_statuses=(429,), total_timeout_seconds=1.01
                ),
            )
    assert requests == 1


@pytest.mark.parametrize(
    ("retry_after", "base_delay", "max_delay", "expected_delay"),
    [
        ("2", 0, 5, 2),
        ("not-a-date", 0.25, 1, 0.25),
    ],
)
async def test_retries_selected_raw_statuses_with_bounded_retry_after(
    monkeypatch: pytest.MonkeyPatch,
    retry_after: str,
    base_delay: float,
    max_delay: float,
    expected_delay: float,
) -> None:
    requests = 0
    sleeps: list[float] = []
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            return httpx.Response(
                503,
                text="upstream unavailable",
                headers={"retry-after": retry_after},
            )
        return httpx.Response(200, json={"name": "milk"})

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr("tenchi.client.asyncio.sleep", fake_sleep)
    async with Client(
        transport=httpx.MockTransport(respond),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        result = await client.call(
            get_item,
            retry=retry_policy(
                retry_on_statuses=(502, 503, 504),
                base_delay_seconds=base_delay,
                max_delay_seconds=max_delay,
                jitter=0,
            ),
        )

    assert result == Item(name="milk")
    assert requests == 2
    assert sleeps == [expected_delay]
    assert [item.status for item in attempts] == [
        "unexpected_response",
        "succeeded",
    ]
    assert [item.status_code for item in attempts] == [503, 200]
    assert [item.will_retry for item in attempts] == [True, False]
    assert [item.retry_delay_seconds for item in attempts] == [
        expected_delay,
        None,
    ]
    assert len(outcomes) == 1
    assert outcomes[0].status == "succeeded"
    assert outcomes[0].attempts == 2


async def test_status_retry_applies_to_declared_application_errors() -> None:
    requests = 0
    attempts: list[ClientAttemptOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            return httpx.Response(
                503,
                json={
                    "code": temporarily_unavailable.code,
                    "message": temporarily_unavailable.message,
                },
                headers={
                    "content-type": "application/json",
                    "x-tenchi-error-source": "app",
                },
            )
        return httpx.Response(200, json={"name": "milk"})

    async with Client(
        transport=httpx.MockTransport(respond),
        attempt_observers=(attempts.append,),
    ) as client:
        result = await client.call(
            get_item,
            retry=retry_policy(
                retry_on_statuses=(503,),
                base_delay_seconds=0,
                max_delay_seconds=0,
                jitter=0,
            ),
        )

    assert result == Item(name="milk")
    assert requests == 2
    assert [item.status for item in attempts] == ["app_error", "succeeded"]
    assert attempts[0].error_code == temporarily_unavailable.code
    assert attempts[0].will_retry is True


async def test_does_not_retry_unselected_or_exhausted_raw_statuses() -> None:
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    requests = 0

    async def unavailable(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(502, text="bad gateway")

    async with Client(
        transport=httpx.MockTransport(unavailable),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(UnexpectedResponseError) as unselected:
            await client.call(
                get_item,
                retry=retry_policy(
                    retry_on_statuses=(503,),
                    base_delay_seconds=0,
                    max_delay_seconds=0,
                    jitter=0,
                ),
            )
    assert unselected.value.status_code == 502
    assert requests == 1
    assert len(attempts) == 1
    assert attempts[0].will_retry is False
    assert len(outcomes) == 1
    assert outcomes[0].status == "unexpected_response"
    assert outcomes[0].attempts == 1

    attempts.clear()
    outcomes.clear()
    requests = 0
    async with Client(
        transport=httpx.MockTransport(unavailable),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(UnexpectedResponseError) as exhausted:
            await client.call(
                get_item,
                retry=retry_policy(
                    max_attempts=2,
                    retry_on_statuses=(502,),
                    base_delay_seconds=0,
                    max_delay_seconds=0,
                    jitter=0,
                ),
            )
    assert exhausted.value.status_code == 502
    assert requests == 2
    assert [item.will_retry for item in attempts] == [True, False]
    assert [item.retry_delay_seconds for item in attempts] == [0, None]
    assert len(outcomes) == 1
    assert outcomes[0].status == "unexpected_response"
    assert outcomes[0].status_code == 502
    assert outcomes[0].attempts == 2


async def test_retries_transport_errors_but_not_invalid_responses() -> None:
    requests = 0

    async def recover(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, json={"name": "milk"})

    policy = retry_policy(
        base_delay_seconds=0,
        max_delay_seconds=0,
        jitter=0,
    )
    async with Client(transport=httpx.MockTransport(recover)) as client:
        assert await client.call(get_item, retry=policy) == Item(name="milk")
    assert requests == 2

    requests = 0

    async def invalid(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, json={"wrong": "shape"})

    async with Client(transport=httpx.MockTransport(invalid)) as client:
        with pytest.raises(UnexpectedResponseError):
            await client.call(get_item, retry=policy)
    assert requests == 1


async def test_retry_configuration_fails_before_io() -> None:
    requests = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, json={"name": "milk"})

    async with Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(
            ConfigurationError,
            match="retrying POST requires allow_unsafe_methods=True",
        ):
            await client.call(
                create_item,
                request=Item(name="milk"),
                retry=retry_policy(),
            )
        with pytest.raises(ConfigurationError, match="undeclared error code"):
            await client.call(
                get_item,
                retry=retry_policy(retry_on=("UNKNOWN",)),
            )
    assert requests == 0


async def test_retry_deadline_cancels_the_attempt_and_reports_timeout() -> None:
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    started = asyncio.Event()

    async def wait_forever(request: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async with Client(
        transport=httpx.MockTransport(wait_forever),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(RetryTimeoutError) as excinfo:
            await client.call(
                get_item,
                retry=retry_policy(total_timeout_seconds=0.01),
            )

    assert started.is_set()
    assert excinfo.value.attempts == 1
    assert [item.status for item in attempts] == ["timed_out"]
    assert [item.status for item in outcomes] == ["timed_out"]
    assert outcomes[0].attempts == 1


async def test_retry_deadline_can_expire_during_backoff() -> None:
    requests = 0
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []

    async def offline(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        raise httpx.ConnectError("offline", request=request)

    async with Client(
        transport=httpx.MockTransport(offline),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(RetryTimeoutError) as excinfo:
            await client.call(
                get_item,
                retry=retry_policy(
                    base_delay_seconds=1,
                    max_delay_seconds=1,
                    jitter=0,
                    total_timeout_seconds=0.01,
                ),
            )

    assert requests == 1
    assert excinfo.value.attempts == 1
    assert [item.status for item in attempts] == ["transport_error"]
    assert attempts[0].will_retry is True
    assert [item.status for item in outcomes] == ["timed_out"]


async def test_retry_deadline_can_expire_during_raw_status_backoff() -> None:
    requests = 0
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []

    async def unavailable(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(
            503,
            text="upstream unavailable",
        )

    async with Client(
        transport=httpx.MockTransport(unavailable),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(RetryTimeoutError) as excinfo:
            await client.call(
                get_item,
                retry=retry_policy(
                    retry_on_statuses=(503,),
                    base_delay_seconds=1,
                    max_delay_seconds=1,
                    jitter=0,
                    total_timeout_seconds=0.01,
                ),
            )

    assert requests == 1
    assert excinfo.value.attempts == 1
    assert [item.status for item in attempts] == ["unexpected_response"]
    assert attempts[0].will_retry is True
    assert attempts[0].retry_delay_seconds == 1
    assert [item.status for item in outcomes] == ["timed_out"]
    assert outcomes[0].attempts == 1


async def test_external_cancellation_is_not_converted_to_retry_timeout() -> None:
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    started = asyncio.Event()

    async def wait_forever(request: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async with Client(
        transport=httpx.MockTransport(wait_forever),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        running = asyncio.create_task(
            client.call(
                get_item,
                retry=retry_policy(total_timeout_seconds=10),
            )
        )
        await started.wait()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

    assert [item.status for item in attempts] == ["cancelled"]
    assert [item.status for item in outcomes] == ["cancelled"]


async def test_external_cancellation_during_retry_after_backoff_is_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = 0
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    backoff_started = asyncio.Event()

    async def unavailable(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(
            503,
            json={
                "code": temporarily_unavailable.code,
                "message": temporarily_unavailable.message,
            },
            headers={
                "content-type": "application/json",
                "x-tenchi-error-source": "app",
                "retry-after": "1",
            },
        )

    async def wait_in_backoff(delay: float) -> None:
        assert delay == 1
        backoff_started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("tenchi.client.asyncio.sleep", wait_in_backoff)
    async with Client(
        transport=httpx.MockTransport(unavailable),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        running = asyncio.create_task(
            client.call(
                get_item,
                retry=retry_policy(
                    retry_on=(temporarily_unavailable.code,),
                    base_delay_seconds=0,
                    max_delay_seconds=1,
                    jitter=0,
                ),
            )
        )
        await backoff_started.wait()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

    assert requests == 1
    assert [item.status for item in attempts] == ["app_error"]
    assert attempts[0].will_retry is True
    assert attempts[0].retry_delay_seconds == 1
    assert [item.status for item in outcomes] == ["cancelled"]
    assert outcomes[0].attempts == 1


async def test_external_cancellation_during_raw_status_backoff_is_preserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []
    backoff_started = asyncio.Event()

    async def unavailable(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            text="upstream unavailable",
            headers={"retry-after": "1"},
        )

    async def wait_in_backoff(delay: float) -> None:
        assert delay == 1
        backoff_started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr("tenchi.client.asyncio.sleep", wait_in_backoff)
    async with Client(
        transport=httpx.MockTransport(unavailable),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        running = asyncio.create_task(
            client.call(
                get_item,
                retry=retry_policy(
                    retry_on_statuses=(503,),
                    base_delay_seconds=0,
                    max_delay_seconds=1,
                    jitter=0,
                ),
            )
        )
        await backoff_started.wait()
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running

    assert [item.status for item in attempts] == ["unexpected_response"]
    assert attempts[0].will_retry is True
    assert attempts[0].retry_delay_seconds == 1
    assert [item.status for item in outcomes] == ["cancelled"]
    assert outcomes[0].attempts == 1


async def test_attempt_observer_time_does_not_consume_the_retry_deadline() -> None:
    attempts: list[ClientAttemptOutcome] = []
    outcomes: list[ClientOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"name": "milk"})

    async def slow_observer(outcome: ClientAttemptOutcome) -> None:
        await asyncio.sleep(0.02)
        attempts.append(outcome)

    async with Client(
        transport=httpx.MockTransport(respond),
        observers=(outcomes.append,),
        attempt_observers=(slow_observer,),
    ) as client:
        result = await client.call(
            get_item,
            retry=retry_policy(total_timeout_seconds=0.01),
        )

    assert result == Item(name="milk")
    assert [item.status for item in attempts] == ["succeeded"]
    assert outcomes[0].completed_at == attempts[0].completed_at


async def test_attempt_observer_time_does_not_consume_deadline_between_retries() -> (
    None
):
    requests = 0

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, json={"name": "milk"})

    async def slow_observer(outcome: ClientAttemptOutcome) -> None:
        await asyncio.sleep(0.02)

    async with Client(
        transport=httpx.MockTransport(respond),
        attempt_observers=(slow_observer,),
    ) as client:
        result = await client.call(
            get_item,
            retry=retry_policy(
                base_delay_seconds=0,
                max_delay_seconds=0,
                total_timeout_seconds=0.01,
            ),
        )

    assert result == Item(name="milk")
    assert requests == 2


async def test_user_timeout_error_is_not_misreported_as_retry_deadline() -> None:
    outcomes: list[ClientOutcome] = []
    attempts: list[ClientAttemptOutcome] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        raise TimeoutError("application timeout")

    async with Client(
        transport=httpx.MockTransport(respond),
        observers=(outcomes.append,),
        attempt_observers=(attempts.append,),
    ) as client:
        with pytest.raises(TimeoutError, match="application timeout"):
            await client.call(
                get_item,
                retry=retry_policy(total_timeout_seconds=1),
            )

    assert [item.status for item in attempts] == ["failed"]
    assert [item.status for item in outcomes] == ["failed"]


def test_retry_policy_accepts_sequences_and_rejects_invalid_values() -> None:
    policy = retry_policy(
        retry_on=[temporarily_unavailable.code],
        retry_on_statuses=[502, 503, 504],
    )
    assert policy.retry_on == (temporarily_unavailable.code,)
    assert policy.retry_on_statuses == (502, 503, 504)

    with pytest.raises(ConfigurationError, match="sequence of error codes"):
        retry_policy(retry_on="TEMPORARILY_UNAVAILABLE")  # pyright: ignore[reportArgumentType]

    with pytest.raises(ConfigurationError, match="sequence of HTTP statuses"):
        retry_policy(retry_on_statuses="503")  # pyright: ignore[reportArgumentType]

    for status in (True, 399, 600, "503"):
        with pytest.raises(
            ConfigurationError,
            match="HTTP statuses from 400 through 599",
        ):
            retry_policy(retry_on_statuses=(status,))  # pyright: ignore[reportArgumentType]

    with pytest.raises(ConfigurationError, match="duplicate HTTP statuses"):
        retry_policy(retry_on_statuses=(503, 503))

    with pytest.raises(ConfigurationError, match="must be a tuple"):
        RetryPolicy(retry_on_statuses=[503])  # pyright: ignore[reportArgumentType]

    with pytest.raises(
        ConfigurationError,
        match="max_delay_seconds must be a finite number at least 0",
    ):
        retry_policy(max_delay_seconds=10**5000)


async def test_jitter_never_exceeds_the_declared_max_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = 0
    sleeps: list[float] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            raise httpx.ConnectError("offline", request=request)
        return httpx.Response(200, json={"name": "milk"})

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def upper_bound(start: float, end: float) -> float:
        del start
        return end

    monkeypatch.setattr("tenchi.client.random.uniform", upper_bound)
    monkeypatch.setattr("tenchi.client.asyncio.sleep", fake_sleep)
    async with Client(transport=httpx.MockTransport(respond)) as client:
        await client.call(
            get_item,
            retry=retry_policy(
                base_delay_seconds=1,
                max_delay_seconds=1,
                jitter=1,
            ),
        )

    assert sleeps == [1]
