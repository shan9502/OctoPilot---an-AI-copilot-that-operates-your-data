"""Tests for Evidence-Driven Analytics, Provenance Tracking, and Claim Integrity."""

import pytest
from app.analytics.engine import AnalyticsEngine
from app.analytics.profiler import DataProfiler
from app.analytics.schemas import (
    AnalyticsMetadata,
    AnalyticsResult,
    AnalyticsStatus,
    ChartArtifact,
    ChartType,
    DatasetPayload,
    InsightEvidence,
    InsightPayload,
    ProvenanceSpec,
    TableArtifact,
)
from app.analytics.selector import VisualizationSelector
from app.analytics.validator import AnalyticsValidator


def test_aggregate_dataset_full_precision_and_provenance():
    """Verify aggregate_dataset computes full precision without early rounding and maps constituent records."""
    raw_rows = [
        {"dept": "Engineering", "salary": 120500.55, "emp_id": 1},
        {"dept": "Engineering", "salary": 135200.75, "emp_id": 2},
        {"dept": "Sales", "salary": 95100.12, "emp_id": 3},
        {"dept": "Sales", "salary": 105400.88, "emp_id": 4},
        {"dept": "Sales", "salary": 80000.00, "emp_id": 5},
    ]

    # 1. Test SUM
    sum_rows, records_by_group = AnalyticsEngine.aggregate_dataset(raw_rows, "dept", "salary", "sum")
    eng_sum = next(r for r in sum_rows if r["dept"] == "Engineering")
    # Full precision sum: 120500.55 + 135200.75 = 255701.3
    assert abs(eng_sum["salary"] - 255701.3) < 1e-6
    assert eng_sum["_count"] == 2
    assert eng_sum["_aggregation"] == "sum"
    assert len(records_by_group["Engineering"]) == 2
    assert len(records_by_group["Sales"]) == 3

    # 2. Test AVG
    avg_rows, _ = AnalyticsEngine.aggregate_dataset(raw_rows, "dept", "salary", "avg")
    eng_avg = next(r for r in avg_rows if r["dept"] == "Engineering")
    expected_eng_avg = (120500.55 + 135200.75) / 2.0
    assert abs(eng_avg["salary"] - expected_eng_avg) < 1e-6
    assert eng_avg["_count"] == 2

    # 3. Test MIN, MAX, MEDIAN, COUNT
    min_rows, _ = AnalyticsEngine.aggregate_dataset(raw_rows, "dept", "salary", "min")
    sales_min = next(r for r in min_rows if r["dept"] == "Sales")
    assert sales_min["salary"] == 80000.00

    max_rows, _ = AnalyticsEngine.aggregate_dataset(raw_rows, "dept", "salary", "max")
    sales_max = next(r for r in max_rows if r["dept"] == "Sales")
    assert sales_max["salary"] == 105400.88

    count_rows, _ = AnalyticsEngine.aggregate_dataset(raw_rows, "dept", "salary", "count")
    sales_count = next(r for r in count_rows if r["dept"] == "Sales")
    assert sales_count["salary"] == 3


def test_selector_handles_duplicate_categories_with_explicit_aggregation():
    """Verify selector detects duplicate categories and performs explicit aggregation with traceable provenance."""
    rows = [
        {"department": "Engineering", "salary": 120000, "name": "Alice"},
        {"department": "Engineering", "salary": 140000, "name": "Bob"},
        {"department": "Marketing", "salary": 90000, "name": "Charlie"},
        {"department": "Marketing", "salary": 110000, "name": "David"},
    ]
    profile = DataProfiler.profile(columns=list(rows[0].keys()), rows=rows)

    # User asks to compare department salaries
    art = VisualizationSelector.select_visualization("compare salary across departments", profile, rows)
    assert art is not None
    assert isinstance(art, ChartArtifact)
    # Salary is non-additive, so explicit AVG is selected
    assert art.aggregation == "avg"
    assert "Average Salary by Department" in art.title
    assert art.provenance is not None
    assert art.provenance.raw_row_count == 4
    assert art.provenance.aggregated_row_count == 2
    assert "Engineering" in art.provenance.records_by_group
    assert len(art.provenance.records_by_group["Engineering"]) == 2
    # Verify calculated data contains 2 rows with average values
    eng_chart_row = next(r for r in art.data if r["department"] == "Engineering")
    assert eng_chart_row["salary"] == 130000.0


def test_selector_handles_additive_currency_metrics():
    """Verify additive metrics like revenue aggregate via SUM with explicit title prefix."""
    rows = [
        {"region": "North", "revenue": 50000, "deal_id": "D1"},
        {"region": "North", "revenue": 70000, "deal_id": "D2"},
        {"region": "South", "revenue": 40000, "deal_id": "D3"},
    ]
    profile = DataProfiler.profile(columns=list(rows[0].keys()), rows=rows)

    art = VisualizationSelector.select_visualization("revenue by region", profile, rows)
    assert art is not None
    assert isinstance(art, ChartArtifact)
    assert art.aggregation == "sum"
    assert "Total Revenue by Region" in art.title
    assert art.provenance is not None
    assert art.provenance.aggregation == "sum"
    north_row = next(r for r in art.data if r["region"] == "North")
    assert north_row["revenue"] == 120000.0


def test_selector_fallback_to_table_when_aggregation_is_ambiguous():
    """Verify that if duplicate categories exist and aggregation cannot be confidently determined, do not invent one; return TableArtifact."""
    rows = [
        {"group_tag": "A", "custom_metric": 42, "item": "i1"},
        {"group_tag": "A", "custom_metric": 88, "item": "i2"},
        {"group_tag": "B", "custom_metric": 15, "item": "i3"},
    ]
    profile = DataProfiler.profile(columns=list(rows[0].keys()), rows=rows)

    # Generic request without explicit sum/avg/count and ambiguous metric
    art = VisualizationSelector.select_visualization("show me custom_metric for groups", profile, rows)
    assert art is not None
    # Crucial requirement: Accuracy takes priority over visual quality. Return table!
    assert isinstance(art, TableArtifact)
    assert art.provenance is not None
    assert art.provenance.calculation_method == "verifiable_tabular_fallback"
    assert art.provenance.aggregation == "none"
    assert len(art.rows) == 3


def test_unsupported_claim_sanitization_in_validator():
    """Verify validator sanitizes unsupported confidence claims when no formal statistical calculation exists."""
    unsupported_insight = InsightPayload(
        text="Department performance showed strong growth (92% confidence).",
        confidence=None,  # No statistical calculation backing this claim
        evidence=InsightEvidence(metric="revenue", values=[100, 200]),
    )
    result = AnalyticsResult(
        schema_version="analytics.v1",
        type="analytics_result",
        status=AnalyticsStatus.SUCCESS,
        dataset=DatasetPayload(columns=["revenue"], rows=[{"revenue": 100}, {"revenue": 200}], row_count=2),
        artifacts=[],
        insights=[unsupported_insight],
        metadata=AnalyticsMetadata(),
    )

    val_res = AnalyticsValidator.validate_and_sanitize(result)
    assert val_res.is_valid
    sanitized_ins = val_res.sanitized_result.insights[0]
    # Unsupported "92% confidence" claim must be stripped
    assert "92% confidence" not in sanitized_ins.text
    assert any("Sanitized unsupported confidence claim" in w for w in val_res.warnings)


def test_preaggregated_sql_data_preserves_provenance():
    """Verify unique SQL result records are marked as sql_preaggregated with complete provenance."""
    rows = [
        {"department": "HR", "avg_salary": 85000},
        {"department": "IT", "avg_salary": 115000},
    ]
    profile = DataProfiler.profile(columns=list(rows[0].keys()), rows=rows)

    art = VisualizationSelector.select_visualization("show department avg_salary", profile, rows)
    assert art is not None
    assert isinstance(art, ChartArtifact)
    assert art.aggregation == "sql_preaggregated"
    assert art.provenance is not None
    assert art.provenance.aggregation == "sql_preaggregated"
    assert art.provenance.raw_row_count == 2
    assert art.provenance.aggregated_row_count == 2
