"""Data Profiler — inspects dataset characteristics for autonomous capability matching."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
import re
from typing import Any


@dataclass
class DataProfile:
    """Summary of structural and statistical characteristics of a dataset."""

    columns: list[str] = field(default_factory=list)
    row_count: int = 0
    dtypes: dict[str, str] = field(default_factory=dict)
    measures: list[str] = field(default_factory=list)
    temporal_dimensions: list[str] = field(default_factory=list)
    categorical_dimensions: list[str] = field(default_factory=list)
    cardinality: dict[str, int] = field(default_factory=dict)
    null_ratios: dict[str, float] = field(default_factory=dict)

    @property
    def has_time_dimension(self) -> bool:
        return len(self.temporal_dimensions) > 0

    @property
    def has_numeric_measure(self) -> bool:
        return len(self.measures) > 0

    @property
    def has_multiple_measures(self) -> bool:
        return len(self.measures) > 1

    @property
    def is_single_metric(self) -> bool:
        return (
            self.row_count == 1
            and len(self.measures) == 1
            and len(self.categorical_dimensions) == 0
            and len(self.temporal_dimensions) == 0
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "columns": self.columns,
            "row_count": self.row_count,
            "dtypes": self.dtypes,
            "measures": self.measures,
            "temporal_dimensions": self.temporal_dimensions,
            "categorical_dimensions": self.categorical_dimensions,
            "cardinality": self.cardinality,
            "null_ratios": self.null_ratios,
            "has_time_dimension": self.has_time_dimension,
            "has_numeric_measure": self.has_numeric_measure,
            "has_multiple_measures": self.has_multiple_measures,
            "is_single_metric": self.is_single_metric,
        }


class DataProfiler:
    """Infers semantic profiles from raw query results."""

    _TEMPORAL_COL_PATTERNS = re.compile(
        r"(date|time|timestamp|year|month|day|quarter|created_at|updated_at|period|hire_date|birth_date)",
        re.IGNORECASE,
    )
    _YEAR_PATTERN = re.compile(r"^(19|20)\d{2}$")

    @classmethod
    def profile(
        cls,
        columns: list[str],
        rows: list[dict[str, Any]],
    ) -> DataProfile:
        if not rows:
            return DataProfile(columns=columns, row_count=0)

        cols = columns or list(rows[0].keys())
        n = len(rows)

        dtypes: dict[str, str] = {}
        measures: list[str] = []
        temporal: list[str] = []
        categorical: list[str] = []
        cardinality: dict[str, int] = {}
        null_ratios: dict[str, float] = {}

        for col in cols:
            values = [row.get(col) for row in rows]
            non_null = [v for v in values if v is not None]
            null_count = n - len(non_null)
            null_ratios[col] = round(null_count / n, 4) if n > 0 else 0.0

            unique_vals = set(str(v) for v in non_null)
            cardinality[col] = len(unique_vals)

            if not non_null:
                dtypes[col] = "unknown"
                continue

            sample = non_null[:50]
            is_temporal = cls._is_temporal(col, sample)
            if is_temporal:
                dtypes[col] = "temporal"
                temporal.append(col)
                continue

            is_numeric, num_type = cls._is_numeric(sample)
            if is_numeric:
                # If column name matches ID or code, and values are integers, treat as categorical / identifier
                col_lower = col.lower()
                is_id = any(
                    col_lower.endswith(suffix)
                    for suffix in ("_id", "_no", "id", "code", "zip", "phone")
                )
                if is_id and num_type == "integer":
                    dtypes[col] = "identifier"
                    categorical.append(col)
                else:
                    dtypes[col] = num_type
                    measures.append(col)
                continue

            # Otherwise string / categorical / boolean
            dtypes[col] = "string"
            categorical.append(col)

        return DataProfile(
            columns=cols,
            row_count=n,
            dtypes=dtypes,
            measures=measures,
            temporal_dimensions=temporal,
            categorical_dimensions=categorical,
            cardinality=cardinality,
            null_ratios=null_ratios,
        )

    @classmethod
    def _is_temporal(cls, col_name: str, sample: list[Any]) -> bool:
        # Check column name hints
        has_col_name_hint = bool(cls._TEMPORAL_COL_PATTERNS.search(col_name))

        # Check sample values
        date_hits = 0
        for val in sample:
            if isinstance(val, (date, datetime)):
                date_hits += 1
                continue
            val_str = str(val).strip()
            if cls._YEAR_PATTERN.match(val_str):
                date_hits += 1
                continue
            # ISO 8601 or common date formats: YYYY-MM-DD, MM/DD/YYYY, etc.
            if re.match(r"^\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?", val_str):
                date_hits += 1
                continue

        # If more than 60% match date format or strong column name hint + 40% match
        ratio = date_hits / len(sample) if sample else 0
        return ratio >= 0.6 or (has_col_name_hint and ratio >= 0.3)

    @classmethod
    def _is_numeric(cls, sample: list[Any]) -> tuple[bool, str]:
        int_hits = 0
        float_hits = 0
        for val in sample:
            if isinstance(val, bool):
                return False, "string"
            if isinstance(val, int):
                int_hits += 1
            elif isinstance(val, float):
                float_hits += 1
            elif isinstance(val, str):
                v_clean = val.strip().replace(",", "")
                try:
                    float_val = float(v_clean)
                    if "." in v_clean:
                        float_hits += 1
                    else:
                        int_hits += 1
                except ValueError:
                    return False, "string"
            else:
                return False, "string"

        total_hits = int_hits + float_hits
        if total_hits >= len(sample) * 0.8:
            return True, "float" if float_hits > 0 else "integer"
        return False, "string"
