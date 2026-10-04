"""Analytics Validator & Graceful Degradation Layer.

Ensures that every analytical artifact adheres strictly to the canonical analytics.v1
contract, contains no NaN/Infinity values, maps only to valid dataset columns,
and degrades gracefully to structured tables if an unsupported or malformed
specification is detected.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.analytics.schemas import (
    AnalyticsResult,
    AnalyticsStatus,
    Artifact,
    ChartArtifact,
    ChartType,
    DatasetPayload,
    ForecastArtifact,
    GracefulFallbackSpec,
    InsightPayload,
    KPIArtifact,
    TableArtifact,
)
from app.logging import get_logger

logger = get_logger(__name__)


class AnalyticsValidationResult:
    """Outcome of validating an AnalyticsResult payload."""

    def __init__(
        self,
        is_valid: bool,
        sanitized_result: AnalyticsResult,
        errors: list[str] | None = None,
        warnings: list[str] | None = None,
    ) -> None:
        self.is_valid = is_valid
        self.sanitized_result = sanitized_result
        self.errors = errors or []
        self.warnings = warnings or []


class AnalyticsValidator:
    """Strict validator and graceful degradation engine for analytics.v1 payloads."""

    SUPPORTED_CHARTS = {
        ChartType.LINE,
        ChartType.STEPPED_LINE,
        ChartType.BAR,
        ChartType.HORIZONTAL_BAR,
        ChartType.AREA,
        ChartType.STACKED_AREA,
        ChartType.SCATTER,
        ChartType.BUBBLE,
        ChartType.HISTOGRAM,
        ChartType.HEATMAP,
        ChartType.BOX_PLOT,
        ChartType.PIE,
        ChartType.DONUT,
        ChartType.COMBO,
        ChartType.FUNNEL,
        ChartType.TIME_SERIES,
        ChartType.GEO_MAP,
        ChartType.TABLE,
    }

    @classmethod
    def validate_and_sanitize(cls, result: AnalyticsResult) -> AnalyticsValidationResult:
        """Validate and coerce artifacts into canonical, error-free format."""
        errors: list[str] = []
        warnings: list[str] = []

        dataset = result.dataset
        dataset_cols = set(dataset.columns or [])

        # 1. Dataset Consistency Check
        if dataset.rows:
            if not dataset_cols:
                dataset.columns = list(dataset.rows[0].keys())
                dataset_cols = set(dataset.columns)
            dataset.row_count = len(dataset.rows)

        # 2. Sanitize NaN & Inf in dataset rows
        sanitized_rows: list[dict[str, Any]] = []
        has_nans = False
        for row in dataset.rows:
            clean_row = {}
            for k, v in row.items():
                if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                    clean_row[k] = None
                    has_nans = True
                else:
                    clean_row[k] = v
            sanitized_rows.append(clean_row)
        dataset.rows = sanitized_rows
        if has_nans:
            warnings.append("Dataset contained NaN or Infinite values which were sanitized to None.")

        # 3. Artifact Validation & Graceful Fallback Coercion
        valid_artifacts: list[Artifact] = []
        for art in result.artifacts:
            # Chart validation
            if isinstance(art, ChartArtifact):
                x_field = art.encoding.x.field if art.encoding and art.encoding.x else (art.x_axis.field if art.x_axis else "x")
                y_field = art.encoding.y.field if art.encoding and art.encoding.y else (art.y_axis.field if art.y_axis else "y")

                # Check if fields exist in dataset or in artifact metadata/data (e.g. histogram bins, custom matrix)
                bin_keys = set(art.metadata.get("bins")[0].keys()) if (art.metadata and art.metadata.get("bins")) else set()
                data_keys = set(art.data[0].keys()) if (art.data and len(art.data) > 0) else set()
                series_keys = {s.field for s in art.series} if art.series else set()
                available_cols = dataset_cols | bin_keys | data_keys | series_keys
                fields_missing = []
                if available_cols:
                    if x_field not in available_cols:
                        fields_missing.append(f"x-axis field '{x_field}'")
                    if y_field not in available_cols and not art.series:
                        fields_missing.append(f"y-axis field '{y_field}'")

                is_supported = art.chart_type in cls.SUPPORTED_CHARTS

                if fields_missing or not is_supported:
                    reason = (
                        f"Missing fields: {', '.join(fields_missing)}"
                        if fields_missing
                        else f"Unsupported chart type '{art.chart_type}'"
                    )
                    warnings.append(
                        f"Chart '{art.title}' downgraded to table due to: {reason}"
                    )
                    # Gracefully degrade to TableArtifact
                    table_fallback = TableArtifact(
                        id=f"{art.id}_table",
                        title=f"{art.title} (Table View)",
                        description=f"Fallback view: {reason}",
                        columns=dataset.columns,
                        rows=dataset.rows[:100],
                        row_count=len(dataset.rows),
                        metadata={"downgraded_from": art.chart_type, "reason": reason},
                    )
                    valid_artifacts.append(table_fallback)
                else:
                    valid_artifacts.append(art)

            # Forecast validation
            elif isinstance(art, ForecastArtifact):
                # Ensure confidence boundaries are consistent
                clean_series = []
                for pt in art.series:
                    if pt.lower_bound is not None and pt.upper_bound is not None:
                        # Fix inverted bounds if any
                        if pt.lower_bound > pt.upper_bound:
                            pt.lower_bound, pt.upper_bound = pt.upper_bound, pt.lower_bound
                            warnings.append(f"Inverted forecast bounds corrected at {pt.timestamp}")
                    clean_series.append(pt)
                art.series = clean_series
                valid_artifacts.append(art)

            # KPI validation
            elif isinstance(art, KPIArtifact):
                if isinstance(art.value, float) and (math.isnan(art.value) or math.isinf(art.value)):
                    art.value = "N/A"
                    warnings.append(f"KPI '{art.title}' value was NaN/Inf and reset to 'N/A'")
                valid_artifacts.append(art)

            else:
                valid_artifacts.append(art)

        result.artifacts = valid_artifacts

        # 4. Insight Evidence & Claim Integrity Validation
        valid_insights: list[InsightPayload] = []
        for ins in result.insights:
            if not ins.text:
                continue
            ev = ins.evidence
            if not ev or not ev.metric:
                warnings.append(f"Insight '{ins.text[:30]}...' omitted due to missing metric evidence.")
                continue

            # Validate unsupported confidence claims (e.g. '92% confidence' without statistical calculation)
            if re.search(r"\b(\d+%\s*confidence|high confidence)\b", ins.text, re.IGNORECASE):
                if ins.confidence is None:
                    ins.text = re.sub(r"\s*\(?\b\d+%\s*confidence\b\)?", "", ins.text, flags=re.IGNORECASE).strip()
                    ins.text = re.sub(r"\s*\(?\bhigh confidence\b\)?", "", ins.text, flags=re.IGNORECASE).strip()
                    warnings.append(f"Sanitized unsupported confidence claim from insight: {ins.id}")

            valid_insights.append(ins)
        result.insights = valid_insights

        # Update metadata warnings
        result.metadata.warnings.extend(warnings)
        if warnings and result.status == AnalyticsStatus.SUCCESS:
            if any("downgraded to table" in w for w in warnings):
                result.status = AnalyticsStatus.FALLBACK

        return AnalyticsValidationResult(
            is_valid=len(errors) == 0,
            sanitized_result=result,
            errors=errors,
            warnings=warnings,
        )
