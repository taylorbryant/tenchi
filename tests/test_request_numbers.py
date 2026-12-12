from uuid import UUID

import pytest
from pydantic import BaseModel

from tenchi import contract, create_app, route, route_group
from tenchi.routes import RouteBindingError
from tenchi.testing import open_client, open_http


class Score(BaseModel):
    score: float | None = None


class PathScore(BaseModel):
    score: float


class Request(BaseModel):
    scores: list[Score]


submit = contract(
    method="POST",
    path="/scores/{score}",
    params=PathScore,
    query=Score,
    headers=Score,
    request=Request,
    status=204,
)


async def record_dispatch(
    params: PathScore,
    query: Score,
    headers: Score,
    request: Request,
    context: list[str],
) -> None:
    context.append("called")


@pytest.mark.parametrize("body", ["NaN", "Infinity", "-Infinity", "1e400", '"nan"'])
async def test_non_finite_numbers_are_rejected_before_dispatch(body: str) -> None:
    calls: list[str] = []
    app = create_app(
        routes=route_group(route(submit, record_dispatch)),
        context_factory=lambda: calls,
    )
    async with open_http(app) as http:
        response = await http.post(
            "/scores/1",
            content='{"scores":[{"score":' + body + "}]}",
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 422
        assert response.json()["code"] == "VALIDATION_ERROR"
    assert not calls


@pytest.mark.parametrize(
    ("url", "headers"),
    [
        ("/scores/nan", {}),
        ("/scores/1?score=-inf", {}),
        ("/scores/1", {"score": "1e999"}),
    ],
)
async def test_non_finite_parameters_are_rejected(
    url: str, headers: dict[str, str]
) -> None:
    calls: list[str] = []
    app = create_app(
        routes=route_group(route(submit, record_dispatch)),
        context_factory=lambda: calls,
    )
    async with open_http(app) as http:
        response = await http.post(url, headers=headers, json={"scores": []})
        assert response.status_code == 422
    assert not calls


@pytest.mark.parametrize("slot", ["params", "query", "headers", "request"])
async def test_client_checks_non_finite_numbers_before_encoding(slot: str) -> None:
    calls: list[str] = []
    app = create_app(
        routes=route_group(route(submit, record_dispatch)),
        context_factory=lambda: calls,
    )
    bad = Score(score=float("nan"))
    async with open_client(app) as client:
        with pytest.raises(ValueError, match="finite"):
            await client.call(
                submit,
                params=PathScore(score=float("inf") if slot == "params" else 1),
                query=bad if slot == "query" else Score(),
                headers=bad if slot == "headers" else Score(),
                request=Request(scores=[bad] if slot == "request" else []),
            )
    assert not calls


async def test_finite_exponents_and_quoted_constants_remain_valid() -> None:
    class Observation(BaseModel):
        label: str
        score: float

    async def echo(request: Observation, context: object) -> Observation:
        return request

    declared = contract(
        method="POST", path="/echo", request=Observation, response=Observation
    )
    app = create_app(routes=route_group(route(declared, echo)), context_factory=object)
    async with open_client(app) as client:
        value = Observation(label="NaN, Infinity, 1e400", score=2.1e90)
        assert await client.call(declared, request=value) == value


def test_route_rejects_a_float_converter_with_an_integer_field() -> None:
    class Params(BaseModel):
        key: int

    async def lookup(params: Params, context: object) -> None:
        pass

    with pytest.raises(RouteBindingError, match=r"key.*float"):
        route(
            contract(
                method="GET", path="/items/{key:float}", params=Params, status=204
            ),
            lookup,
        )


@pytest.mark.parametrize("converter", ["uuid", "int", "float"])
def test_route_rejects_incompatible_converters(converter: str) -> None:
    class Params(BaseModel):
        key: str

    async def lookup(params: Params, context: object) -> None:
        pass

    with pytest.raises(RouteBindingError, match=r"key.*converter"):
        route(
            contract(
                method="GET",
                path="/items/{key:" + converter + "}",
                params=Params,
                status=204,
            ),
            lookup,
        )


async def test_uuid_converter_preserves_typed_path() -> None:
    class Params(BaseModel):
        key: UUID

    async def lookup(params: Params, context: object) -> UUID:
        return params.key

    declared = contract(
        method="GET", path="/items/{key:uuid}", params=Params, response=UUID
    )
    app = create_app(
        routes=route_group(route(declared, lookup)), context_factory=object
    )
    params = Params(key=UUID(int=123))
    async with open_client(app) as client:
        assert await client.call(declared, params=params) == params.key
