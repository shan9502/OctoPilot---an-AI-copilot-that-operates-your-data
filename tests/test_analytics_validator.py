"""Tests for AnalyticsValidator and graceful degradation."""

from __future__ import annotations

import pytest

from app.analytics.schemas import (
    AnalyticsResult,
    AnalyticsStatus,
    ChartArtifact,
    ChartEncoding,
    ChartType,
    DatasetPayload,
    EncodingDataType,
    EncodingField,
    ForecastArtifact,
    ForecastSeriesPoint,
    InsightEvidence,
    InsightPayload,
    KPIArtifact,
    TableArtifact,
)
from app.analytics.validator import AnalyticsValidator


def test_validator_preserves_valid_result():
    """Valid chart and insight pass cleanly."""
    res = AnalyticsResult(
        dataset=DatasetPayload(
            columns=["year", "salary"],
            rows=[{"year": 2021, "salary": 60000}, {"year": 2022, "salary": 65000}],
        ),
        artifacts=[
            ChartArtifact(
                title="Salary by Year",
                chart_type=ChartType.LINE,
                encoding=ChartEncoding(
                    x=EncodingField(field="year", type=EncodingDataType.TEMPORAL),
                    y=EncodingField(field="salary", type=EncodingDataType.QUANTITATIVE),
                ),
            )
        ],
        insights=[
            InsightPayload(
                text="Salary increased by 8.3%",
                evidence=InsightEvidence(metric="salary", values=[60000, 65000]),
            )
        ],
    )
    val = AnalyticsValidator.validate_and_sanitize(res)
    assert val.is_valid
    assert len(val.sanitized_result.artifacts) == 1
    assert isinstance(val.sanitized_result.artifacts[0], ChartArtifact)
    assert len(val.sanitized_result.insights) == 1


def test_validator_graceful_fallback_for_missing_column():
    """Chart referencing non-existent field degrades gracefully to TableArtifact."""
    res = AnalyticsResult(
        dataset=DatasetPayload(
            columns=["year", "headcount"],
            rows=[{"year": 2021, "headcount": 50}],
        ),
        artifacts=[
            ChartArtifact(
                title="Faulty Chart",
                chart_type=ChartType.BAR,
                encoding=ChartEncoding(
                    x=EncodingField(field="year"),
                    y=EncodingField(field="non_existent_metric"),  # Missing!
                ),
            )
        ],
    )
    val = AnalyticsValidator.validate_and_sanitize(res)
    assert val.is_valid
    assert val.sanitized_result.status == AnalyticsStatus.FALLBACK
    # Downscaled to table
    assert isinstance(val.sanitized_result.artifacts[0], TableArtifact)
    assert "non_existent_metric" in val.warnings[0]


def test_validator_sanitizes_nan_values():
    """NaN values in dataset rows and KPI are sanitized to None and 'N/A'."""
    res = AnalyticsResult(
        dataset=DatasetPayload(
            columns=["val"],
            rows=[{"val": float("nan")}],
        ),
        artifacts=[KPIArtifact(title="Bad KPI", value=float("nan"))],
    )
    val = AnalyticsValidator.validate_and_sanitize(res)
    assert val.sanitized_result.dataset.rows[0]["val"] is None
    assert val.sanitized_result.artifacts[0].value == "N/A"


def test_validator_fixes_inverted_forecast_bounds():
    """Inverted forecast bounds (lower > upper) are corrected automatically."""
    res = AnalyticsResult(
        artifacts=[
            ForecastArtifact(
                title="Forecast",
                time_dimension="year",
                measure="metric",
                series=[
                    ForecastSeriesPoint(
                        timestamp="2025",
                        value=100.0,
                        lower_bound=120.0,  # Inverted!
                        upper_bound=80.0,
                    )
                ],
            )
        ]
    )
    val = AnalyticsValidator.validate_and_sanitize(res)
    forecast = val.sanitized_result.artifacts[0]
    assert forecast.series[0].lower_bound == 80.0
    assert forecast.series[0].upper_bound == 120.0
