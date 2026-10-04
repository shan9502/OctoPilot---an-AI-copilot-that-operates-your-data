"""Export utilities for analytical datasets."""

from __future__ import annotations

import base64
import csv
import io
from typing import Any


def export_dataset_to_csv(columns: list[str], rows: list[dict[str, Any]]) -> str:
    """Export tabular rows to formatted CSV string."""
    cols = columns or (list(rows[0].keys()) if rows else [])
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return output.getvalue()


def export_dataset_to_base64_csv(columns: list[str], rows: list[dict[str, Any]]) -> str:
    """Export dataset to base64-encoded CSV for direct frontend download."""
    csv_text = export_dataset_to_csv(columns, rows)
    return base64.b64encode(csv_text.encode("utf-8")).decode("ascii")
