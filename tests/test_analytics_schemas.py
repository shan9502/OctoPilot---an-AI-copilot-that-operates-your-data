"""Tests for canonical analytics.v1 contracts and serialization."""

from __future__ import annotations

import json
import pytest

from app.analytics.schemas import (
    AnalyticsMetadata,
    AnalyticsResult,
    AnalyticsStatus,
    AnomalyArtifact,
    AnomalyPoint,
    ChartArtifact,
    ChartEncoding,
    ChartType,
    DatasetPayload,
    EncodingDataType,
    EncodingField,
    ForecastArtifact,
    ForecastSeriesPoint,
    GracefulFallbackSpec,
    InsightEvidence,
    InsightPayload,
    InsightSeverity,
    KPIArtifact,
    KPIDelta,
    TableArtifact,
)


def test_dataset_payload_auto_sync():
    """Dataset payload automatically syncs row_count and columns from rows."""
    rows = [{"year": 2021, "revenue": 100}, {"year": 2022, "revenue": 150}]
    ds = DatasetPayload(rows=rows)
    assert ds.row_count == 2
    assert "year" in ds.columns
    assert "revenue" in ds.columns


def test_kpi_artifact_structure():
    """KPI artifact contains title, value, unit, and comparative delta."""
    kpi = KPIArtifact(
        title="Total Revenue",
        value=1500000,
        unit="USD",
        delta=KPIDelta(value=12.5, direction="up", comparison="vs 2023"),
    )
    assert kpi.type == "kpi"
    assert kpi.value == 1500000
    assert kpi.delta.direction == "up"


def test_chart_artifact_semantic_encoding():
    """Chart artifact stores semantic encodings and fallback specs."""
    chart = ChartArtifact(
        title="Revenue by Year",
        chart_type=ChartType.LINE,
        encoding=ChartEncoding(
            x=EncodingField(field="year", type=EncodingDataType.TEMPORAL, title="Year"),
            y=EncodingField(field="revenue", type=EncodingDataType.QUANTITATIVE, title="Revenue ($)"),
        ),
        fallback=GracefulFallbackSpec(chart_type="table", reason="Fallback to tabular view"),
    )
    assert chart.type == "chart"
    assert chart.chart_type == ChartType.LINE
    assert chart.encoding.x.field == "year"
    assert chart.encoding.y.field == "revenue"
    assert chart.fallback.chart_type == "table"


def test_forecast_artifact_boundaries():
    """Forecast artifact tracks observed vs projected series with confidence intervals."""
    forecast = ForecastArtifact(
        title="Projected Salary Trend",
        time_dimension="year",
        measure="salary",
        horizon=2,
        confidence_level=0.95,
        model_method="exponential_smoothing",
        series=[
            ForecastSeriesPoint(timestamp="2023", status="observed", value=70000.0),
            ForecastSeriesPoint(
                timestamp="2024",
                status="predicted",
                value=75000.0,
                lower_bound=71000.0,
                upper_bound=79000.0,
            ),
        ],
    )
    assert forecast.type == "forecast"
    assert len(forecast.series) == 2
    assert forecast.series[1].status == "predicted"
    assert forecast.series[1].lower_bound == 71000.0


def test_evidence_backed_insight():
    """Insights require evidence structure with verified metrics and values."""
    insight = InsightPayload(
        text="Average salary increased 18.4% between 2022 and 2025.",
        severity=InsightSeverity.POSITIVE,
        confidence=0.94,
        evidence=InsightEvidence(
            metric="average_salary",
            dimension="year",
            period=["2022", "2025"],
            values=[62000.0, 73400.0],
            delta_percentage=18.38,
        ),
    )
    assert insight.type == "insight"
    assert insight.evidence.metric == "average_salary"
    assert insight.evidence.delta_percentage == 18.38
    assert insight.confidence == 0.94


def test_canonical_analytics_result_serialization():
    """AnalyticsResult serializes cleanly to JSON adhering to analytics.v1."""
    res = AnalyticsResult(
        schema_version="analytics.v1",
        type="analytics_result",
        status=AnalyticsStatus.SUCCESS,
        dataset=DatasetPayload(
            columns=["year", "headcount"],
            rows=[{"year": 2023, "headcount": 50}, {"year": 2024, "headcount": 65}],
        ),
        artifacts=[
            KPIArtifact(title="Headcount Growth", value=65, unit="Employees"),
            ChartArtifact(
                title="Headcount Progression",
                chart_type=ChartType.BAR,
                encoding=ChartEncoding(
                    x=EncodingField(field="year", type=EncodingDataType.TEMPORAL),
                    y=EncodingField(field="headcount", type=EncodingDataType.QUANTITATIVE),
                ),
            ),
        ],
        insights=[
            InsightPayload(
                text="Headcount grew by 30% in 2024.",
                severity=InsightSeverity.INFO,
                confidence=0.98,
                evidence=InsightEvidence(
                    metric="headcount",
                    period=["2023", "2024"],
                    values=[50, 65],
                    delta_percentage=30.0,
                ),
            )
        ],
        metadata=AnalyticsMetadata(
            skills_invoked=["data_analysis_skill"],
            tools_used=["query_data", "aggregate_data"],
            sample_size=2,
            execution_time_ms=15.2,
        ),
    )

    dumped = res.to_sanitized_dict()
    assert dumped["schema_version"] == "analytics.v1"
    assert dumped["status"] == "success"
    assert len(dumped["artifacts"]) == 2
    assert dumped["artifacts"][0]["type"] == "kpi"
    assert dumped["artifacts"][1]["type"] == "chart"

    # Must be valid json string
    json_str = json.dumps(dumped)
    loaded = json.loads(json_str)
    assert loaded["artifacts"][1]["chart_type"] == "bar"


def test_nan_and_infinity_sanitization():
    """Floats with NaN or Infinity are safely converted to None during serialization."""
    res = AnalyticsResult(
        dataset=DatasetPayload(
            columns=["val"],
            rows=[{"val": 1.0}, {"val": float("nan")}, {"val": float("inf")}],
        ),
        artifacts=[KPIArtifact(title="NaN metric", value=float("nan"))],
    )
    sanitized = res.to_sanitized_dict()
    assert sanitized["dataset"]["rows"][1]["val"] is None
    assert sanitized["dataset"]["rows"][2]["val"] is None
    assert sanitized["artifacts"][0]["value"] is None
    # Verify JSON encoding succeeds without errors
    json.dumps(sanitized)
