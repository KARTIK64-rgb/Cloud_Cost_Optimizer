"""Small helpers for cleaning values produced by the LLM and rounding money."""

from __future__ import annotations

import re
from typing import Any

_NUMBER_CLEANUP = re.compile(r"[,\s₹$€£]|INR|Rs\.?", re.IGNORECASE)


def coerce_number(value: Any) -> Any:
    """Turn numeric strings such as ``"₹1,650"`` or ``"720"`` into numbers.

    Values that cannot be converted are returned unchanged, so schema
    validation still reports them as errors instead of hiding the problem.
    """
    if isinstance(value, bool) or not isinstance(value, str):
        return value
    cleaned = _NUMBER_CLEANUP.sub("", value)
    try:
        number = float(cleaned)
    except ValueError:
        return value
    return int(number) if number.is_integer() else number


def money(value: float) -> int | float:
    """Round to paise and drop the decimal part when it is zero (``1650.0`` -> ``1650``)."""
    rounded = round(float(value), 2)
    return int(rounded) if rounded.is_integer() else rounded


def pick_keys(data: dict[str, Any], keys: tuple[str, ...] | list[str]) -> dict[str, Any]:
    """Return only ``keys`` from ``data`` (drops extra fields the model invented)."""
    return {key: data[key] for key in keys if key in data}
