"""Database query result normalization layer.

Ensures that all database-native Python objects (date, datetime, Decimal, UUID, bytes,
memoryview, timedelta, etc.) returned by database drivers (e.g. psycopg2, asyncpg,
SQLAlchemy) are systematically transformed into standard, JSON-safe, and LLM-safe
representations before crossing the connector boundary into capabilities, repositories,
agent nodes, or API responses.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
import json
import math
from typing import Any
import uuid


def normalize_value(val: Any) -> Any:
    """Recursively convert a database-native value into a JSON-safe, LLM-safe primitive."""
    if val is None:
        return None

    # bool must be checked before int because bool is a subclass of int in Python
    if isinstance(val, bool):
        return val

    if isinstance(val, int):
        return val

    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val

    if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
        return val.isoformat()

    if isinstance(val, datetime.timedelta):
        return str(val)

    if isinstance(val, Decimal):
        if val.is_nan() or val.is_infinite():
            return None
        if val % 1 == 0:
            return int(val)
        try:
            return float(val)
        except (OverflowError, ValueError):
            return str(val)

    if isinstance(val, uuid.UUID):
        return str(val)

    if isinstance(val, (bytes, bytearray, memoryview)):
        raw_bytes = bytes(val)
        try:
            return raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            return f"\\x{raw_bytes.hex()}"

    if isinstance(val, dict):
        return {str(k): normalize_value(v) for k, v in val.items()}

    if isinstance(val, (list, tuple, set, frozenset)):
        return [normalize_value(x) for x in val]

    if hasattr(val, "isoformat") and callable(getattr(val, "isoformat")):
        return val.isoformat()

    # Fallback: check if standard JSON can serialize it; if not, cast to str
    try:
        json.dumps(val)
        return val
    except (TypeError, OverflowError):
        return str(val)


def normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize a single database record mapping into JSON-safe primitives."""
    return {str(k): normalize_value(v) for k, v in row.items()}


def normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize a list of database records."""
    return [normalize_row(r) for r in rows]
