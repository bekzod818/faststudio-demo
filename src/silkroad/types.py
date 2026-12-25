"""Custom column types and their FastStudio field adapters (ADR-0019).

Each type is a ``TypeDecorator`` so the adapter can match it by class:

- ``UZS``: whole Uzbek som, stored as ``NUMERIC(14, 0)``, edited as a decimal;
- ``Rating``: a 1-5 star rating, edited and filtered as a choice;
- ``HexColor``: ``#rrggbb``, validated on the server (the ``color`` widget
  is only a UI hint);
- ``Attributes``: a small flat JSON object of product attributes.
"""

from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from typing import Any

from faststudio.fields import TIME, FieldAdapter
from sqlalchemy import Numeric, SmallInteger, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator

#: The largest price or total the demo accepts: one trillion som.
MAX_UZS = Decimal(10**12)
MAX_ATTRIBUTES = 20
MAX_ATTRIBUTES_BYTES = 2048
_HEX_COLOR = re.compile(r"^#[0-9a-f]{6}$")
RATING_VALUES = ("1", "2", "3", "4", "5")
#: (value, label): the label is language-neutral stars.
RATING_CHOICES = tuple((value, "★" * int(value)) for value in RATING_VALUES)


class UZS(TypeDecorator[Decimal]):
    impl = Numeric(14, 0)
    cache_ok = True


class Rating(TypeDecorator[int]):
    impl = SmallInteger
    cache_ok = True


class HexColor(TypeDecorator[str]):
    impl = String(7)
    cache_ok = True


class Attributes(TypeDecorator[dict[str, Any]]):
    impl = JSONB
    cache_ok = True


def _uzs_to_python(value: Decimal) -> Decimal:
    if value != value.to_integral_value():
        raise ValueError("whole som only")
    if value < 0 or value > MAX_UZS:
        raise ValueError("out of range")
    return value


def _rating_to_python(value: str) -> int:
    if value not in RATING_VALUES:
        raise ValueError("rating must be 1 to 5")
    return int(value)


def _color_to_python(value: str) -> str:
    color = value.strip().lower()
    if not _HEX_COLOR.fullmatch(color):
        raise ValueError("use #rrggbb")
    return color


def _attributes_to_python(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise TypeError("an object is required")
    if len(value) > MAX_ATTRIBUTES:
        raise ValueError("too many attributes")
    for key, item in value.items():
        if not isinstance(key, str) or not 0 < len(key) <= 40:
            raise ValueError("keys are 1-40 characters")
        if isinstance(item, bool) or not isinstance(item, str | int | float):
            raise ValueError("values are strings or numbers")
        if isinstance(item, float) and not math.isfinite(item):
            raise ValueError("numbers must be finite")
    if len(json.dumps(value, ensure_ascii=False).encode()) > MAX_ATTRIBUTES_BYTES:
        raise ValueError("too large")
    return value


UZS_ADAPTER = FieldAdapter(
    match=UZS,
    field_type="decimal",
    to_python=_uzs_to_python,
    to_wire=lambda value: str(int(value)),
    supports=frozenset({"order"}),
)
RATING_ADAPTER = FieldAdapter(
    match=Rating,
    field_type="enum",
    choices=RATING_CHOICES,
    to_python=_rating_to_python,
    to_wire=str,
    supports=frozenset({"filter", "order"}),
)
COLOR_ADAPTER = FieldAdapter(
    match=HexColor,
    field_type="string",
    max_length=7,
    to_python=_color_to_python,
    to_wire=lambda value: value,
)
ATTRIBUTES_ADAPTER = FieldAdapter(
    match=Attributes,
    field_type="json",
    to_python=_attributes_to_python,
    to_wire=lambda value: value,
)

FIELD_ADAPTERS = (UZS_ADAPTER, RATING_ADAPTER, COLOR_ADAPTER, ATTRIBUTES_ADAPTER, TIME)
