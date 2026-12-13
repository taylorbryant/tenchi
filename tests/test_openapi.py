from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any

import httpx
import pytest
from openapi_spec_validator import validate
from pydantic import (
    BaseModel,
    Field,
    PlainSerializer,
    computed_field,
    create_model,
    field_serializer,
    field_validator,
)

from tenchi.contracts import contract
from tenchi.errors import ConfigurationError, ErrorDef
from tenchi.openapi import openapi_route, openapi_schema, swagger_ui_route
from tenchi.routes import route, route_group
from tenchi.server import create_app


class Item(BaseModel):
    name: str


class ItemParams(BaseModel):
    item_id: str


class SearchQuery(BaseModel):
    term: str
    limit: int = 10


class CommandHeaders(BaseModel):
    idempotency_key: str = Field(min_length=1, max_length=128)


BrokenSerializedInteger = Annotated[
    int,
    PlainSerializer(lambda _: "not-an-integer"),
]


class BrokenRoundTripPayload(BaseModel):
    value: str

    @field_validator("value")
    @classmethod
    def reject_serialized_value(cls, value: str) -> str:
        if value == "wire-invalid":
            raise ValueError("value is not accepted at the boundary")
        return value

    @field_serializer("value")
    def serialize_value(self, value: str) -> str:
        return "wire-invalid"


@dataclass(frozen=True, slots=True)
class Context:
    pass


item_missing = ErrorDef(code="ITEM_MISSING", status=404, message="Item missing")
item_gone = ErrorDef(code="ITEM_GONE", status=404, message="Item gone")


async def create_item(request: Item, context: Context) -> Item:
    return request


async def get_item(params: ItemParams, context: Context) -> Item:
    return Item(name=params.item_id)


async def search_items(query: SearchQuery, context: Context) -> list[Item]:
    return []


async def clear_items(context: Context) -> None:
    return None


def make_group():
    return route_group(
        route(
            contract(
                method="POST", path="/items", request=Item, response=Item, status=201
            ),
            create_item,
        ),
        route(
            contract(
                method="GET",
                path="/items/{item_id}",
                params=ItemParams,
                response=Item,
                errors=(item_missing, item_gone),
            ),
            get_item,
        ),
        route(
            contract(
                method="GET", path="/search", query=SearchQuery, response=list[Item]
            ),
            search_items,
        ),
        route(contract(method="DELETE", path="/items", status=204), clear_items),
    )


def make_document():
    return openapi_schema(make_group(), title="Items", version="1.2.3")


def test_document_skeleton() -> None:
    document = make_document()

    assert document["openapi"] == "3.1.0"
    assert document["info"] == {"title": "Items", "version": "1.2.3"}
    assert set(document["paths"]) == {"/items", "/items/{item_id}", "/search"}
    assert set(document["paths"]["/items"]) == {"post", "delete"}


def test_openapi_publishes_validated_named_examples_and_idempotency() -> None:
    class AliasedItem(BaseModel):
        item_name: str = Field(alias="itemName")

    async def create_aliased_item(
        request: AliasedItem,
        headers: CommandHeaders,
        context: Context,
    ) -> AliasedItem:
        return request

    declared = contract(
        method="POST",
        path="/aliased-items",
        request=AliasedItem,
        headers=CommandHeaders,
        response=AliasedItem,
        status=201,
        idempotency_key=True,
        request_examples={"create": AliasedItem(itemName="example")},
        response_examples={"created": AliasedItem(itemName="example")},
    )

    document = openapi_schema(
        route_group(route(declared, create_aliased_item)),
        title="Items",
        version="1",
    )
    operation = document["paths"]["/aliased-items"]["post"]

    assert operation["x-tenchi-idempotency-key"] == "Idempotency-Key"
    assert (
        next(
            parameter
            for parameter in operation["parameters"]
            if parameter["name"].casefold() == "idempotency-key"
        )["required"]
        is True
    )
    assert operation["requestBody"]["content"]["application/json"]["examples"] == {
        "create": {"value": {"itemName": "example"}}
    }
    assert operation["responses"]["201"]["content"]["application/json"]["examples"] == {
        "created": {"value": {"itemName": "example"}}
    }


def test_openapi_rejects_examples_that_serialize_outside_the_published_schema() -> None:
    async def broken(context: Context) -> BrokenSerializedInteger:
        return 1

    declared = contract(
        method="GET",
        path="/broken",
        response=BrokenSerializedInteger,  # pyright: ignore[reportArgumentType]
        response_examples={"broken": 1},
    )

    with pytest.raises(
        ConfigurationError,
        match=(
            "response status 200 example 'broken' does not satisfy its published schema"
        ),
    ):
        openapi_schema(
            route_group(route(declared, broken)),
            title="Items",
            version="1",
        )


@pytest.mark.parametrize("direction", ["request", "response"])
def test_openapi_rejects_examples_that_do_not_round_trip_through_pydantic(
    direction: str,
) -> None:
    example = BrokenRoundTripPayload(value="source-valid")

    async def receive(
        request: BrokenRoundTripPayload,
        context: Context,
    ) -> None:
        return None

    async def read(context: Context) -> BrokenRoundTripPayload:
        return BrokenRoundTripPayload(value="source-valid")

    if direction == "request":
        declared = contract(
            method="POST",
            path="/broken-request-round-trip",
            request=BrokenRoundTripPayload,
            status=204,
            request_examples={"broken": example},
        )
        bound = route(declared, receive)
    else:
        declared = contract(
            method="GET",
            path="/broken-response-round-trip",
            response=BrokenRoundTripPayload,
            response_examples={"broken": example},
        )
        bound = route(declared, read)

    with pytest.raises(
        ConfigurationError,
        match=f"{direction}.*example 'broken' does not satisfy its published schema",
    ):
        openapi_schema(
            route_group(bound),
            title="Items",
            version="1",
        )


def test_openapi_rejects_invalid_request_examples_without_echoing_payloads() -> None:
    async def create(request: Item, context: Context) -> Item:
        return request

    declared = contract(
        method="POST",
        path="/invalid-example",
        request=Item,
        response=Item,
        request_examples={"invalid": {"private_payload": "do-not-echo"}},
    )

    with pytest.raises(ConfigurationError) as excinfo:
        openapi_schema(
            route_group(route(declared, create)),
            title="Items",
            version="1",
        )

    assert "request example 'invalid' does not satisfy its published schema" in str(
        excinfo.value
    )
    assert "private_payload" not in str(excinfo.value)
    assert "do-not-echo" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None


def test_openapi_isolates_examples_from_mutating_serializers() -> None:
    def serialize_values(values: list[int]) -> list[int]:
        values.append(2)
        return values

    class MutatingExample(BaseModel):
        values: Annotated[
            list[int],
            PlainSerializer(serialize_values, return_type=list[int]),
        ]

    original = MutatingExample(values=[1])

    async def read(context: Context) -> MutatingExample:
        return MutatingExample(values=[1])

    declared = contract(
        method="GET",
        path="/mutating-example",
        response=MutatingExample,
        response_examples={"value": original},
    )
    document = openapi_schema(
        route_group(route(declared, read)),
        title="Items",
        version="1",
    )

    assert original.values == [1]
    assert document["paths"]["/mutating-example"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["examples"]["value"]["value"] == {"values": [1, 2]}


def test_openapi_rejects_bare_string_tag_sequences() -> None:
    with pytest.raises(ConfigurationError, match="tags must be a sequence"):
        openapi_route(make_group(), title="Items", version="1", tags="docs")


def test_openapi_rejects_malformed_document_metadata_and_security() -> None:
    with pytest.raises(ConfigurationError, match="title must be a non-empty string"):
        openapi_schema(make_group(), title=42, version="1")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError, match="version must be a non-empty string"):
        openapi_schema(make_group(), title="Items", version="")
    with pytest.raises(ConfigurationError, match="description must be a string"):
        openapi_schema(
            make_group(),
            title="Items",
            version="1",
            description=42,  # pyright: ignore[reportArgumentType]
        )
    with pytest.raises(ConfigurationError, match="security must be a mapping"):
        openapi_schema(
            make_group(),
            title="Items",
            version="1",
            security="bearer",  # pyright: ignore[reportArgumentType]
        )
    with pytest.raises(ConfigurationError, match="scheme 'bearer' must be a mapping"):
        openapi_schema(
            make_group(),
            title="Items",
            version="1",
            security={  # pyright: ignore[reportArgumentType]
                "bearer": "http"
            },
        )


def test_openapi_rejects_query_and_header_shapes_without_a_wire_encoding() -> None:
    class NestedQuery(BaseModel):
        filters: dict[str, str]

    async def nested_query(query: NestedQuery, context: Context) -> None:
        return None

    nested = route_group(
        route(contract(method="GET", path="/nested", query=NestedQuery), nested_query)
    )
    with pytest.raises(
        ConfigurationError,
        match="query input field 'filters' must serialize as a scalar",
    ):
        openapi_schema(nested, title="Items", version="1")

    class RepeatedHeaders(BaseModel):
        x_values: list[str]

    async def repeated_headers(headers: RepeatedHeaders, context: Context) -> None:
        return None

    repeated = route_group(
        route(
            contract(method="GET", path="/repeated-header", headers=RepeatedHeaders),
            repeated_headers,
        )
    )
    with pytest.raises(
        ConfigurationError,
        match="header input field 'x_values' must serialize as one scalar value",
    ):
        openapi_schema(repeated, title="Items", version="1")

    def serialize_nested(value: int) -> dict[str, int]:
        return {"value": value}

    class SerializedQuery(BaseModel):
        value: Annotated[
            int,
            PlainSerializer(serialize_nested, return_type=dict[str, int]),
        ]

    async def serialized_query(query: SerializedQuery, context: Context) -> None:
        return None

    serialized = route_group(
        route(
            contract(method="GET", path="/serialized", query=SerializedQuery),
            serialized_query,
        )
    )
    with pytest.raises(
        ConfigurationError,
        match="query input field 'value' must serialize as a scalar",
    ):
        openapi_schema(serialized, title="Items", version="1")


def test_fixed_tuple_query_fields_use_repeated_parameter_encoding() -> None:
    class FixedQuery(BaseModel):
        values: tuple[str, int]

    async def search(query: FixedQuery, context: Context) -> None:
        return None

    routes = route_group(
        route(contract(method="GET", path="/fixed", query=FixedQuery), search)
    )

    document = openapi_schema(routes, title="Items", version="1")
    parameter = document["paths"]["/fixed"]["get"]["parameters"][0]

    assert parameter["name"] == "values"
    assert parameter["schema"]["type"] == "array"
    assert parameter["schema"]["prefixItems"] == [
        {"type": "string"},
        {"type": "integer"},
    ]


def test_request_body_and_success_response() -> None:
    operation = make_document()["paths"]["/items"]["post"]

    assert operation["operationId"] == "create_item"
    body_schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert body_schema["properties"]["name"] == {"title": "Name", "type": "string"}
    assert "201" in operation["responses"]
    assert (
        operation["responses"]["201"]["content"]["application/json"]["schema"]["type"]
        == "object"
    )


def test_success_response_headers_are_documented_with_wire_names() -> None:
    class ResultKind(StrEnum):
        CREATED = "created"
        RESTORED = "restored"

    class CreatedHeaders(BaseModel):
        location: str = Field(alias="Location")
        kind: ResultKind = Field(alias="X-Result-Kind")
        note: str | None = Field(default=None, alias="X-Note")

    declared = contract(
        method="POST",
        path="/created",
        request=Item,
        response=Item,
        response_headers=CreatedHeaders,
        status=201,
    )

    def response_headers(item: Item) -> CreatedHeaders:
        return CreatedHeaders(
            Location=f"/items/{item.name}",
            **{"X-Result-Kind": ResultKind.CREATED},
        )

    document = openapi_schema(
        route_group(route(declared, create_item, response_headers=response_headers)),
        title="X",
        version="1",
    )
    headers = document["paths"]["/created"]["post"]["responses"]["201"]["headers"]

    assert headers["Location"] == {
        "required": True,
        "schema": {"title": "Location", "type": "string"},
    }
    assert headers["X-Result-Kind"]["required"] is True
    assert headers["X-Result-Kind"]["schema"] == {
        "$ref": "#/components/schemas/ResultKind"
    }
    assert headers["X-Note"]["required"] is False


def test_response_header_fields_must_validate_their_wire_representation() -> None:
    class ComputedHeaders(BaseModel):
        source: str = Field(alias="X-Source")

        @computed_field(alias="X-Computed")
        @property
        def computed(self) -> str:
            return self.source.upper()

    declared = contract(
        method="GET",
        path="/computed-headers",
        response=Item,
        response_headers=ComputedHeaders,
    )

    def response_headers(item: Item) -> ComputedHeaders:
        return ComputedHeaders(**{"X-Source": item.name})

    async def handler(context: Context) -> Item:
        return Item(name="x")

    with pytest.raises(ConfigurationError, match="same field names"):
        openapi_schema(
            route_group(route(declared, handler, response_headers=response_headers)),
            title="X",
            version="1",
        )


def test_path_parameters_are_required() -> None:
    operation = make_document()["paths"]["/items/{item_id}"]["get"]

    assert operation["parameters"] == [
        {
            "name": "item_id",
            "in": "path",
            "required": True,
            "schema": {"title": "Item Id", "type": "string"},
        }
    ]


def test_query_parameters_reflect_field_requiredness() -> None:
    parameters = {
        parameter["name"]: parameter
        for parameter in make_document()["paths"]["/search"]["get"]["parameters"]
    }

    assert parameters["term"]["in"] == "query"
    assert parameters["term"]["required"] is True
    assert parameters["limit"]["required"] is False


def test_list_response_references_component() -> None:
    document = make_document()
    schema = document["paths"]["/search"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]

    assert schema == {
        "items": {"$ref": "#/components/schemas/Item"},
        "type": "array",
    }
    assert "Item" in document["components"]["schemas"]


def test_declared_errors_become_responses() -> None:
    responses = make_document()["paths"]["/items/{item_id}"]["get"]["responses"]

    assert responses["404"]["description"] == (
        "ITEM_MISSING: Item missing; ITEM_GONE: Item gone"
    )
    assert responses["404"]["content"]["application/json"]["schema"] == {
        "allOf": [
            {"$ref": "#/components/schemas/ErrorResponse"},
            {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "enum": ["ITEM_MISSING", "ITEM_GONE"],
                    }
                },
            },
        ]
    }
    assert responses["404"]["headers"]["x-tenchi-error-source"] == {
        "description": "Error source.",
        "required": True,
        "schema": {"type": "string", "enum": ["app"]},
    }


def test_framework_errors_are_explicit_and_machine_readable() -> None:
    document = make_document()

    for operations in document["paths"].values():
        for operation in operations.values():
            internal = operation["responses"]["500"]
            assert internal["content"]["application/json"]["schema"]["allOf"][1][
                "properties"
            ]["code"]["enum"] == ["INTERNAL_SERVER_ERROR"]
            assert internal["headers"]["x-tenchi-error-source"]["schema"]["enum"] == [
                "framework"
            ]

    validation = document["paths"]["/items"]["post"]["responses"]["422"]
    assert validation["content"]["application/json"]["schema"]["allOf"][1][
        "properties"
    ]["code"]["enum"] == ["VALIDATION_ERROR"]
    assert validation["headers"]["x-tenchi-error-source"]["schema"]["enum"] == [
        "framework"
    ]
    validate(document)


def test_starlette_path_converters_are_normalized_for_openapi() -> None:
    class NumericParams(BaseModel):
        item_id: int

    declared = contract(
        method="GET",
        path="/items/{item_id:int}",
        params=NumericParams,
        response=Item,
    )

    async def handler(params: NumericParams, context: Context) -> Item:
        return Item(name=str(params.item_id))

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="1"
    )

    assert "/items/{item_id}" in document["paths"]
    assert "/items/{item_id:int}" not in document["paths"]


def test_converter_routes_that_collide_in_openapi_are_rejected() -> None:
    class Params(BaseModel):
        item_id: int

    first = contract(
        method="GET", path="/items/{item_id:int}", params=Params, response=Item
    )
    second = contract(
        method="GET", path="/items/{item_id:str}", params=Params, response=Item
    )

    async def handler(params: Params, context: Context) -> Item:
        return Item(name=str(params.item_id))

    group = route_group(route(first, handler), route(second, handler))

    with pytest.raises(
        ConfigurationError, match=r"duplicate route GET /items/\{item_id\}"
    ):
        openapi_schema(group, title="X", version="1")


def test_equivalent_templates_with_different_parameter_names_are_rejected() -> None:
    class FirstParams(BaseModel):
        first: str

    class SecondParams(BaseModel):
        second: str

    first = contract(
        method="GET", path="/items/{first}", params=FirstParams, response=Item
    )
    second = contract(
        method="POST", path="/items/{second}", params=SecondParams, response=Item
    )

    async def get_item(params: FirstParams, context: Context) -> Item:
        return Item(name=params.first)

    async def replace_item(params: SecondParams, context: Context) -> Item:
        return Item(name=params.second)

    group = route_group(route(first, get_item), route(second, replace_item))

    with pytest.raises(ConfigurationError, match="conflicting route templates"):
        openapi_schema(group, title="X", version="1")


def test_explicit_head_and_get_operations_share_one_document_path() -> None:
    get_contract = contract(method="GET", path="/items", response=Item)
    head_contract = contract(method="HEAD", path="/items", response=None, status=204)

    async def get_items(context: Context) -> Item:
        return Item(name="x")

    async def head_items(context: Context) -> None:
        return None

    document = openapi_schema(
        route_group(
            route(get_contract, get_items),
            route(head_contract, head_items),
        ),
        title="X",
        version="1",
    )

    assert set(document["paths"]["/items"]) == {"get", "head"}


def test_validation_error_response_tracks_validated_inputs() -> None:
    document = make_document()

    assert "422" in document["paths"]["/items"]["post"]["responses"]
    assert "422" in document["paths"]["/search"]["get"]["responses"]
    # No request, params, or query: nothing for the framework to reject.
    assert "422" not in document["paths"]["/items"]["delete"]["responses"]


def test_empty_response_has_no_content() -> None:
    response = make_document()["paths"]["/items"]["delete"]["responses"]["204"]

    assert response == {"description": "Successful response"}


def test_duplicate_use_case_names_get_unique_operation_ids() -> None:
    first = contract(method="GET", path="/a", response=Item)
    second = contract(method="GET", path="/b", response=Item)

    async def handler(context: Context) -> Item:
        return Item(name="x")

    group = route_group(route(first, handler), route(second, handler))
    document = openapi_schema(group, title="X", version="0")

    assert document["paths"]["/a"]["get"]["operationId"] == "handler"
    assert document["paths"]["/b"]["get"]["operationId"] == "handler_2"


def test_header_parameters_use_hyphenated_names() -> None:
    class AuthHeaders(BaseModel):
        x_api_key: str

    declared = contract(
        method="GET", path="/secure", headers=AuthHeaders, response=Item
    )

    async def handler(headers: AuthHeaders, context: Context) -> Item:
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    operation = document["paths"]["/secure"]["get"]

    assert operation["parameters"] == [
        {
            "name": "x-api-key",
            "in": "header",
            "required": True,
            "schema": {"title": "X Api Key", "type": "string"},
        }
    ]
    assert "422" in operation["responses"]


def test_pydantic_aliases_are_documented_as_wire_names() -> None:
    class AliasedParams(BaseModel):
        item_id: str = Field(alias="id")

    class AliasedItem(BaseModel):
        title: str = Field(alias="wireTitle")

    declared = contract(
        method="POST",
        path="/aliased/{id}",
        params=AliasedParams,
        request=AliasedItem,
        response=AliasedItem,
    )

    async def handler(
        params: AliasedParams, request: AliasedItem, context: Context
    ) -> AliasedItem:
        return request

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="1"
    )
    operation = document["paths"]["/aliased/{id}"]["post"]

    assert operation["parameters"][0]["name"] == "id"
    request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
    response_schema = operation["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert set(request_schema["properties"]) == {"wireTitle"}
    assert set(response_schema["properties"]) == {"wireTitle"}


@pytest.mark.parametrize("slot", ["query", "headers"])
def test_scalar_mapping_input_slots_are_rejected(slot: str) -> None:
    declared = (
        contract(method="GET", path="/scalar", query=int)
        if slot == "query"
        else contract(method="GET", path="/scalar", headers=int)
    )

    async def query_handler(query: int, context: Context) -> None:
        return None

    async def headers_handler(headers: int, context: Context) -> None:
        return None

    handler = query_handler if slot == "query" else headers_handler
    group = route_group(route(declared, handler))

    with pytest.raises(ConfigurationError, match="object-shaped"):
        openapi_schema(group, title="X", version="1")


def test_recursive_query_input_is_rejected_without_a_wire_encoding() -> None:
    class RecursiveQuery(BaseModel):
        term: str = ""
        child: "RecursiveQuery | None" = None

    declared = contract(method="GET", path="/recursive", query=RecursiveQuery)

    async def handler(query: RecursiveQuery, context: Context) -> None:
        return None

    with pytest.raises(
        ConfigurationError,
        match="field 'child' must serialize as a scalar or an array of scalar values",
    ):
        openapi_schema(route_group(route(declared, handler)), title="X", version="1")


def test_group_level_errors_are_documented_on_every_route() -> None:
    unauthorized = ErrorDef(code="UNAUTHORIZED", status=401, message="Unauthorized")
    group = route_group(make_group(), errors=(unauthorized,))

    document = openapi_schema(group, title="X", version="0")

    for path, operations in document["paths"].items():
        for operation in operations.values():
            assert "401" in operation["responses"], path


def test_operation_metadata_flows_from_the_contract() -> None:
    declared = contract(
        method="GET",
        path="/meta",
        response=Item,
        summary="Get the item",
        description="Longer prose.",
        tags=("items", "admin"),
        deprecated=True,
    )

    async def handler(context: Context) -> Item:
        """Docstring that should NOT be used."""
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    operation = document["paths"]["/meta"]["get"]

    assert operation["summary"] == "Get the item"
    assert operation["description"] == "Longer prose."
    assert operation["tags"] == ["items", "admin"]
    assert operation["deprecated"] is True


def test_description_falls_back_to_use_case_docstring() -> None:
    declared = contract(method="GET", path="/doc", response=Item)

    async def handler(context: Context) -> Item:
        """Fetch the item from the repository."""
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )

    assert (
        document["paths"]["/doc"]["get"]["description"]
        == "Fetch the item from the repository."
    )


def test_media_types_flow_into_content_keys() -> None:
    declared = contract(
        method="POST",
        path="/raw",
        request=bytes,
        request_media_type="application/octet-stream",
        response=str,
        response_media_type="text/plain",
    )

    async def handler(request: bytes, context: Context) -> str:
        return "ok"

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    operation = document["paths"]["/raw"]["post"]

    body_content = operation["requestBody"]["content"]
    assert list(body_content) == ["application/octet-stream"]
    assert body_content["application/octet-stream"]["schema"] == {
        "format": "binary",
        "type": "string",
    }
    response_content = operation["responses"]["200"]["content"]
    assert list(response_content) == ["text/plain"]
    assert response_content["text/plain"]["schema"] == {"type": "string"}


def test_declared_error_headers_are_documented() -> None:
    throttled = ErrorDef(
        code="THROTTLED",
        status=429,
        message="Slow down",
        headers=("Retry-After",),
    )
    declared = contract(
        method="GET", path="/limited", response=Item, errors=(throttled,)
    )

    async def handler(context: Context) -> Item:
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    response = document["paths"]["/limited"]["get"]["responses"]["429"]

    assert response["headers"] == {
        "x-tenchi-error-source": {
            "description": "Error source.",
            "required": True,
            "schema": {"type": "string", "enum": ["app"]},
        },
        "Retry-After": {"schema": {"type": "string"}},
    }


def test_declared_error_headers_are_deduplicated_case_insensitively() -> None:
    first = ErrorDef(
        code="FIRST_LIMIT",
        status=429,
        message="First",
        headers=("Retry-After",),
    )
    second = ErrorDef(
        code="SECOND_LIMIT",
        status=429,
        message="Second",
        headers=("retry-after",),
    )
    declared = contract(
        method="GET", path="/limited", response=Item, errors=(first, second)
    )

    async def handler(context: Context) -> Item:
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="1"
    )

    assert document["paths"]["/limited"]["get"]["responses"]["429"]["headers"] == {
        "x-tenchi-error-source": {
            "description": "Error source.",
            "required": True,
            "schema": {"type": "string", "enum": ["app"]},
        },
        "Retry-After": {"schema": {"type": "string"}},
    }


def test_nested_models_split_only_when_input_and_output_differ() -> None:
    class Line(BaseModel):
        price: int

        @computed_field
        @property
        def total(self) -> int:
            return 2 * self.price

    class Order(BaseModel):
        line: Line
        item: Item

    async def submit(request: list[Order], context: Context) -> list[Order]:
        return request

    async def read(context: Context) -> list[Order]:
        return []

    write_route = route(
        contract(
            method="POST", path="/orders", request=list[Order], response=list[Order]
        ),
        submit,
    )
    read_route = route(
        contract(method="GET", path="/orders", response=list[Order]), read
    )
    group = route_group(read_route, write_route)
    document = openapi_schema(group, title="Orders", version="1")
    validate(document)
    assert document == openapi_schema(
        route_group(write_route, read_route), title="Orders", version="1"
    )

    operation = document["paths"]["/orders"]["post"]
    request = operation["requestBody"]["content"]["application/json"]["schema"]
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]
    components = document["components"]["schemas"]
    for schema, mode in [(request, "Input"), (response, "Output")]:
        assert schema["items"] == {"$ref": f"#/components/schemas/Order-{mode}"}
        fields = components[f"Order-{mode}"]["properties"]
        assert fields["line"] == {"$ref": f"#/components/schemas/Line-{mode}"}
        assert fields["item"] == {"$ref": "#/components/schemas/Item"}
    assert "total" not in components["Line-Input"]["properties"]
    assert components["Line-Output"]["properties"]["total"]["readOnly"] is True


def test_excluded_nested_field_still_splits_parent_components() -> None:
    class Line(BaseModel):
        price: int

        @computed_field
        @property
        def total(self) -> int:
            return 2 * self.price

    class Parent(BaseModel):
        line: Line | None = Field(default=None, exclude=True)

    async def submit(request: Parent, context: Context) -> list[Parent]:
        return [request]

    async def lines(context: Context) -> list[Line]:
        return []

    write = route(
        contract(method="POST", path="/parents", request=Parent, response=list[Parent]),
        submit,
    )
    read = route(contract(method="GET", path="/lines", response=list[Line]), lines)
    document = openapi_schema(
        route_group(make_group(), write, read), title="Orders", version="1"
    )
    validate(document)
    assert document == openapi_schema(
        route_group(read, write, make_group()), title="Orders", version="1"
    )
    assert document["paths"]["/items"] == make_document()["paths"]["/items"]

    operation = document["paths"]["/parents"]["post"]
    request = operation["requestBody"]["content"]["application/json"]["schema"]
    response = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert request == {"$ref": "#/components/schemas/Parent-Input"}
    assert response["items"] == {"$ref": "#/components/schemas/Parent-Output"}
    media = document["paths"]["/lines"]["get"]["responses"]["200"]["content"]
    assert media["application/json"]["schema"]["items"] == {
        "$ref": "#/components/schemas/Line-Output"
    }
    components = document["components"]["schemas"]
    line = components["Parent-Input"]["properties"]["line"]
    assert {"$ref": "#/components/schemas/Line-Input"} in line["anyOf"]
    assert "line" not in components["Parent-Output"]["properties"]
    assert "total" not in components["Line-Input"]["properties"]
    assert components["Line-Output"]["properties"]["total"]["readOnly"] is True


def test_openapi_separates_nested_serializer_schemas_across_routes() -> None:
    class Measurement(BaseModel):
        value: int

        @field_serializer("value")
        def as_text(self, value: int) -> str:
            return str(value)

    class Reading(BaseModel):
        data: Measurement

    async def submit(request: Reading, context: Context) -> None:
        pass

    async def read(context: Context) -> Reading:
        return Reading(data=Measurement(value=3))

    group = route_group(
        route(
            contract(method="POST", path="/readings", request=Reading, status=204),
            submit,
        ),
        route(
            contract(
                method="GET",
                path="/readings",
                response=Reading,
                response_examples={"sample": Reading(data=Measurement(value=3))},
            ),
            read,
        ),
    )
    document = openapi_schema(group, title="Readings", version="1")
    validate(document)
    components = document["components"]["schemas"]
    input_field = components["Measurement-Input"]["properties"]["value"]
    output_field = components["Measurement-Output"]["properties"]["value"]
    assert input_field["type"] == "integer"
    assert output_field["type"] == "string"
    media = document["paths"]["/readings"]["get"]["responses"]["200"]["content"]
    assert media["application/json"]["examples"]["sample"]["value"] == {
        "data": {"value": "3"}
    }


def test_conflicting_component_names_are_rejected() -> None:
    class First(BaseModel):
        a: int

    # A second, different model with the same class name — as happens
    # when two features each define e.g. an ``Item``.
    conflicting = create_model("First", b=(str, ...))

    async def one(context: Context) -> list[First]:
        return [First(a=1)]

    async def two(context: Context) -> Any:
        raise NotImplementedError

    two.__annotations__["return"] = list[conflicting]

    group = route_group(
        route(contract(method="GET", path="/one", response=list[First]), one),
        route(contract(method="GET", path="/two", response=list[conflicting]), two),
    )

    with pytest.raises(ValueError, match="conflicting schemas for component 'First'"):
        openapi_schema(group, title="X", version="0")


def test_user_error_response_component_does_not_replace_framework_envelope() -> None:
    class ErrorResponse(BaseModel):
        value: int

    declared = contract(
        method="GET",
        path="/collision",
        response=list[ErrorResponse],
        errors=(item_missing,),
    )

    async def handler(context: Context) -> list[ErrorResponse]:
        return [ErrorResponse(value=1)]

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="1"
    )
    components = document["components"]["schemas"]
    success_schema = document["paths"]["/collision"]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    error_schema = document["paths"]["/collision"]["get"]["responses"]["404"][
        "content"
    ]["application/json"]["schema"]

    assert success_schema["items"] == {"$ref": "#/components/schemas/ErrorResponse"}
    assert set(components["ErrorResponse"]["properties"]) == {"value"}
    envelope_reference = error_schema["allOf"][0]["$ref"]
    assert envelope_reference != "#/components/schemas/ErrorResponse"
    framework_component = envelope_reference.rsplit("/", 1)[-1]
    assert set(components[framework_component]["properties"]) == {
        "code",
        "message",
        "details",
        "request_id",
    }


def test_framework_error_component_allocation_is_route_order_independent() -> None:
    class ErrorResponse(BaseModel):
        first: int

    class ErrorResponse_2(BaseModel):
        second: int

    first_contract = contract(
        method="GET",
        path="/first",
        response=list[ErrorResponse],
        errors=(item_missing,),
    )
    second_contract = contract(
        method="GET",
        path="/second",
        response=list[ErrorResponse_2],
    )

    async def first(context: Context) -> list[ErrorResponse]:
        return []

    async def second(context: Context) -> list[ErrorResponse_2]:
        return []

    document = openapi_schema(
        route_group(route(first_contract, first), route(second_contract, second)),
        title="X",
        version="1",
    )
    components = document["components"]["schemas"]
    error_schema = document["paths"]["/first"]["get"]["responses"]["404"]["content"][
        "application/json"
    ]["schema"]

    assert set(components["ErrorResponse"]["properties"]) == {"first"}
    assert set(components["ErrorResponse_2"]["properties"]) == {"second"}
    assert error_schema["allOf"][0]["$ref"] not in {
        "#/components/schemas/ErrorResponse",
        "#/components/schemas/ErrorResponse_2",
    }


def test_declared_422_merges_with_framework_validation_error() -> None:
    unprocessable = ErrorDef(code="UNPROCESSABLE", status=422, message="Nope")
    declared = contract(
        method="POST",
        path="/strict",
        request=Item,
        response=Item,
        errors=(unprocessable,),
    )

    async def handler(request: Item, context: Context) -> Item:
        return request

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    description = document["paths"]["/strict"]["post"]["responses"]["422"][
        "description"
    ]
    response = document["paths"]["/strict"]["post"]["responses"]["422"]

    assert "UNPROCESSABLE" in description
    assert "VALIDATION_ERROR" in description
    assert response["content"]["application/json"]["schema"]["allOf"][1]["properties"][
        "code"
    ]["enum"] == ["UNPROCESSABLE", "VALIDATION_ERROR"]
    assert response["headers"]["x-tenchi-error-source"]["schema"]["enum"] == [
        "app",
        "framework",
    ]


def test_error_code_enum_deduplicates_app_and_framework_codes() -> None:
    overlapping = ErrorDef(
        code="VALIDATION_ERROR",
        status=422,
        message="Application validation failed",
    )
    declared = contract(
        method="POST",
        path="/overlap",
        request=Item,
        response=Item,
        errors=(overlapping,),
    )

    document = openapi_schema(
        route_group(route(declared, create_item)), title="Test", version="1.0.0"
    )
    response = document["paths"]["/overlap"]["post"]["responses"]["422"]

    assert response["content"]["application/json"]["schema"]["allOf"][1]["properties"][
        "code"
    ]["enum"] == ["VALIDATION_ERROR"]
    assert response["headers"]["x-tenchi-error-source"]["schema"]["enum"] == [
        "app",
        "framework",
    ]


def test_duplicate_routes_are_rejected() -> None:
    declared = contract(method="GET", path="/dup", response=Item)

    async def handler(context: Context) -> Item:
        return Item(name="x")

    group = route_group(route(declared, handler), route(declared, handler))

    with pytest.raises(ValueError, match="duplicate route GET /dup"):
        openapi_schema(group, title="X", version="0")


def test_security_schemes_apply_globally() -> None:
    document = openapi_schema(
        make_group(),
        title="Items",
        version="1.2.3",
        security={"bearerAuth": {"type": "http", "scheme": "bearer"}},
    )

    assert document["security"] == [{"bearerAuth": []}]
    assert document["components"]["securitySchemes"] == {
        "bearerAuth": {"type": "http", "scheme": "bearer"}
    }
    for operations in document["paths"].values():
        for operation in operations.values():
            assert "security" not in operation


def test_multiple_security_schemes_are_all_required() -> None:
    document = openapi_schema(
        make_group(),
        title="Items",
        version="1.2.3",
        security={
            "bearerAuth": {"type": "http", "scheme": "bearer"},
            "apiKeyAuth": {"type": "apiKey", "in": "header", "name": "x-key"},
        },
    )

    assert document["security"] == [{"bearerAuth": [], "apiKeyAuth": []}]


def test_public_operations_are_exempt_from_security() -> None:
    open_contract = contract(
        method="GET",
        path="/health",
        response=Item,
        public=True,
    )
    closed_contract = contract(
        method="GET", path="/closed", response=Item, tags=("health",)
    )

    async def handler(context: Context) -> Item:
        return Item(name="x")

    document = openapi_schema(
        route_group(route(open_contract, handler), route(closed_contract, handler)),
        title="X",
        version="0",
        security={"apiKeyAuth": {"type": "apiKey", "in": "header", "name": "x-key"}},
    )

    assert document["paths"]["/health"]["get"]["security"] == []
    assert "security" not in document["paths"]["/closed"]["get"]


def test_webhook_requirement_is_documented_with_security_exemption() -> None:
    webhook_contract = contract(
        method="POST",
        path="/webhook",
        request=Item,
        response=Item,
        public=True,
        webhook=True,
    )

    async def handler(request: Item, context: Context) -> Item:
        return request

    document = openapi_schema(
        route_group(route(webhook_contract, handler)),
        title="X",
        version="0",
        security={"bearerAuth": {"type": "http", "scheme": "bearer"}},
    )

    operation = document["paths"]["/webhook"]["post"]
    assert operation["x-tenchi-webhook"] is True
    assert operation["security"] == []
    validate(document)


def test_documents_without_security_are_unchanged() -> None:
    document = make_document()

    assert "security" not in document
    assert "securitySchemes" not in document.get("components", {})


async def test_openapi_route_serves_document_without_documenting_itself() -> None:
    group = make_group()
    app = create_app(
        routes=route_group(group, openapi_route(group, title="Items", version="1.2.3")),
        context_factory=Context,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        response = await client.get("/openapi.json")

    assert response.status_code == 200
    document = response.json()
    assert document["info"] == {"title": "Items", "version": "1.2.3"}
    assert "/openapi.json" not in document["paths"]


def test_openapi_route_is_public_by_default_and_can_be_protected() -> None:
    group = make_group()

    assert openapi_route(group, title="Items", version="1").contract.public is True
    assert (
        openapi_route(group, title="Items", version="1", public=False).contract.public
        is False
    )


async def test_swagger_ui_route_serves_a_pinned_root_path_safe_page() -> None:
    group = make_group()
    app = create_app(
        routes=route_group(
            group,
            openapi_route(group, title="Items", version="1.2.3"),
            swagger_ui_route(title="Items <API>"),
        ),
        context_factory=Context,
    )

    transport = httpx.ASGITransport(app=app, root_path="/service")
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver/service"
    ) as client:
        response = await client.get("/docs")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert "<title>Items &lt;API&gt;</title>" in response.text
    assert 'url: "openapi.json"' in response.text
    assert "swagger-ui-dist@5.32.9" in response.text
    assert (
        'integrity="sha384-9Q2fpS+xeS4ffJy6CagnwoUl+4ldAYhOs9pgZuEKxypVModhmZFzeMlvVsAjf7uT"'
        in response.text
    )
    assert (
        'integrity="sha384-7FpIrfnye9wip2SqkAsMf4AwNYHk26Vh4hFxfZsWK6dr1Zr2Ig5fk25hy9lNlGHq"'
        in response.text
    )


async def test_swagger_ui_route_supports_protection_and_self_hosted_assets() -> None:
    group = make_group()
    declared = swagger_ui_route(
        path="/internal/docs/ui",
        openapi_path="/internal/openapi.json",
        public=False,
        swagger_js_url="/assets/swagger.js",
        swagger_css_url="/assets/swagger.css",
        swagger_favicon_url="/assets/favicon.svg",
    )

    assert declared.contract.public is False
    assert declared.contract.response_media_type == "text/html; charset=utf-8"

    app = create_app(
        routes=route_group(
            group,
            openapi_route(
                group,
                title="Items",
                version="1",
                path="/internal/openapi.json",
            ),
            declared,
        ),
        context_factory=Context,
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        response = await client.get("/internal/docs/ui")

    assert 'url: "../openapi.json"' in response.text
    assert 'src="/assets/swagger.js"' in response.text
    assert 'href="/assets/swagger.css"' in response.text
    assert 'href="/assets/favicon.svg"' in response.text
    assert "integrity=" not in response.text


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"path": "docs"}, "path must be a static absolute route path"),
        ({"path": "/docs/../ui"}, "path must be a static absolute route path"),
        ({"openapi_path": "/openapi/{name}"}, "openapi_path must be"),
        ({"openapi_path": "/docs"}, "must be different"),
        ({"title": " "}, "title must be a non-empty string"),
        ({"swagger_js_url": ""}, "swagger_js_url must be"),
        ({"swagger_css_url": ""}, "swagger_css_url must be"),
        ({"swagger_favicon_url": ""}, "swagger_favicon_url must be"),
    ],
)
def test_swagger_ui_route_rejects_invalid_options(
    kwargs: dict[str, Any], message: str
) -> None:
    with pytest.raises(ConfigurationError, match=message):
        swagger_ui_route(**kwargs)  # pyright: ignore[reportArgumentType]


def test_request_bodies_document_framework_body_errors() -> None:
    document = make_document()

    assert "413" in document["paths"]["/items"]["post"]["responses"]
    assert "415" in document["paths"]["/items"]["post"]["responses"]
    # No request body: nothing to cap.
    assert "413" not in document["paths"]["/search"]["get"]["responses"]
    assert "415" not in document["paths"]["/search"]["get"]["responses"]


def test_sunset_becomes_a_vendor_extension() -> None:
    from datetime import UTC, datetime

    declared = contract(
        method="GET",
        path="/old",
        response=Item,
        deprecated=True,
        sunset=datetime(2027, 1, 1, tzinfo=UTC),
    )

    async def handler(context: Context) -> Item:
        return Item(name="x")

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )
    operation = document["paths"]["/old"]["get"]

    assert operation["deprecated"] is True
    assert operation["x-sunset"] == "2027-01-01T00:00:00+00:00"


def test_document_with_lifecycle_metadata_is_valid_openapi() -> None:
    from datetime import UTC, datetime

    from openapi_spec_validator import validate

    declared = contract(
        method="POST",
        path="/old",
        request=Item,
        response=Item,
        deprecated=datetime(2026, 6, 1, tzinfo=UTC),
        sunset=datetime(2027, 1, 1, tzinfo=UTC),
        max_request_bytes=1024,
    )

    async def handler(request: Item, context: Context) -> Item:
        return request

    document = openapi_schema(
        route_group(route(declared, handler)), title="X", version="0"
    )

    validate(document)  # x-sunset and the 413 must not break OAS 3.1
    assert document["paths"]["/old"]["post"]["x-sunset"] == "2027-01-01T00:00:00+00:00"
