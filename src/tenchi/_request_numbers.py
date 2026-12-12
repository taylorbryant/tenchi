"""Reject non-finite HTTP inputs before dispatch or serialization."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Collection, Mapping
from contextlib import suppress
from dataclasses import fields, is_dataclass
from decimal import Decimal
from typing import cast

from pydantic import BaseModel


class NonFiniteInput(ValueError):
    def __init__(self) -> None:
        super().__init__("Request numbers must be finite")


def _finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise NonFiniteInput
    return value


# Only reparse potential constants and overflowing numbers. A quoted "NaN"
# stays a string. Pydantic still owns typed decoding, including JSON-only types.
_SUSPECT = re.compile(rb"NaN|Infinity|[0-9][eE][+-]?[0-9]|[0-9]{309}")


def check_json_numbers(body: bytes) -> None:
    if _SUSPECT.search(body):
        # Leave malformed documents to the normal request error handler.
        with suppress(json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            json.loads(
                body,
                parse_constant=_finite_float,
                parse_float=_finite_float,
                parse_int=str,
            )


def check_finite(value: object) -> None:
    """Check typed values too, including numbers parsed from parameter strings."""
    pending = [value]
    seen: set[int] = set()
    while pending:
        item = pending.pop()
        if isinstance(item, float):
            if not math.isfinite(item):
                raise NonFiniteInput
            continue
        if isinstance(item, Decimal):
            if not item.is_finite():
                raise NonFiniteInput
            continue
        if isinstance(item, str | bytes | bytearray | int | range) or item is None:
            continue
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, BaseModel):
            pending.extend(getattr(item, name) for name in type(item).model_fields)
            if item.model_extra:
                pending.append(item.model_extra)
        elif is_dataclass(item) and not isinstance(item, type):
            pending.extend(getattr(item, field.name) for field in fields(item))
        elif isinstance(item, Mapping):
            mapping = cast(Mapping[object, object], item)
            pending.extend(mapping.keys())
            pending.extend(mapping.values())
        elif isinstance(item, Collection):
            pending.extend(cast(Collection[object], item))
