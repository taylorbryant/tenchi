"""Allocate OpenAPI components across Pydantic input and output modes."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter
from pydantic.json_schema import JsonSchemaMode

from .contracts import Contract
from .errors import ConfigurationError
from .routes import RouteGroup

_REF_TEMPLATE = "#/components/schemas/{model}"
type _Key = tuple[int, JsonSchemaMode]
type _Schema = dict[str, Any]


@dataclass(frozen=True, slots=True)
class OpenApiSchemas:
    roots: dict[_Key, _Schema]
    components: dict[str, _Schema]

    def input(self, annotation: Any) -> _Schema:
        return self.roots[id(annotation), "validation"]

    def output(self, annotation: Any) -> _Schema:
        return self.roots[id(annotation), "serialization"]


def _boundaries(contract: Contract[Any, Any]) -> Iterator[tuple[Any, JsonSchemaMode]]:
    for annotation in (
        contract.params,
        contract.query,
        contract.headers,
        contract.request,
    ):
        if annotation is not None:
            yield annotation, "validation"
    if contract.responses:
        for definition in contract.responses:
            for annotation in (definition.body, definition.headers):
                if annotation is not None:
                    yield annotation, "serialization"
    else:
        for annotation in (contract.response, contract.response_headers):
            if annotation is not None:
                yield annotation, "serialization"


def _merge(components: dict[str, _Schema], definitions: dict[str, _Schema]) -> None:
    for name, schema in definitions.items():
        if components.setdefault(name, schema) != schema:
            raise ConfigurationError(
                f"openapi: conflicting schemas for component {name!r}; "
                "give distinct models different names"
            )


def collect_schemas(routes: RouteGroup) -> OpenApiSchemas:
    # Keep standalone roots inline as before. Contracts retain their annotations
    # for this entire call, including annotations that cannot be dictionary keys.
    roots: dict[_Key, _Schema] = {}
    adapters: dict[_Key, TypeAdapter[Any]] = {}
    definitions: dict[_Key, dict[str, _Schema]] = {}
    inputs: dict[str, _Schema] = {}
    outputs: dict[str, _Schema] = {}
    for item in routes:
        for annotation, mode in _boundaries(item.contract):
            key = (id(annotation), mode)
            if key in roots:
                continue
            try:
                adapter = TypeAdapter(annotation)
                schema = adapter.json_schema(
                    mode=mode, by_alias=True, ref_template=_REF_TEMPLATE
                )
            except Exception as exc:
                raise ConfigurationError(
                    f"openapi_schema: route {item.contract.name!r} has a type "
                    f"Pydantic cannot document: {exc}"
                ) from exc
            roots[key] = schema
            definitions[key] = schema.pop("$defs", {})
            adapters[key] = adapter
            _merge(inputs if mode == "validation" else outputs, definitions[key])

    conflicts = {
        name for name in inputs.keys() & outputs.keys() if inputs[name] != outputs[name]
    }
    if not conflicts:
        return OpenApiSchemas(roots, inputs | outputs)

    # Joint generation can promote an inline parent to a named component.
    # Its other mode may exclude the conflicting child entirely. Bring those
    # boundaries into the same allocation until no new names collide.
    affected: list[tuple[int, JsonSchemaMode, TypeAdapter[Any]]] = []
    while True:
        for key, children in list(definitions.items()):
            if not conflicts.isdisjoint(children):
                affected.append((*key, adapters[key]))
                del definitions[key]
        try:
            joint, document = TypeAdapter.json_schemas(
                affected, by_alias=True, ref_template=_REF_TEMPLATE
            )
        except Exception as exc:
            names = ", ".join(sorted(conflicts))
            raise ConfigurationError(
                f"openapi: cannot separate input and output schemas for {names}: {exc}"
            ) from exc
        components: dict[str, _Schema] = document.get("$defs", {})
        conflicts = {
            name
            for children in definitions.values()
            for name, child in children.items()
            if name in components and components[name] != child
        }
        if not conflicts:
            break

    for children in definitions.values():
        _merge(components, children)
    roots.update(joint)
    return OpenApiSchemas(roots, components)
