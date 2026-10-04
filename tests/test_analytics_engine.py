"""Tests for deterministic AnalyticsEngine operations and export tools."""

from __future__ import annotations

import pytest

from app.analytics.engine import AnalyticsEngine
from app.analytics.export import export_dataset_to_csv


def test_compute_descriptive_stats():
    """Verify mean, median, IQR, and histogram bins calculation."""
    rows = [{"salary": 50000}, {"salary": 60000}, {"salary": 70000}, {"salary": 80000}, {"salary": 90000}]
    stats = AnalyticsEngine.compute_descriptive_stats(rows, "salary")

    assert stats["count"] == 5
    assert stats["mean"] == 70000.0
    assert stats["median"] == 70000.0
    assert stats["min"] == 50000.0
    assert stats["max"] == 90000.0
    assert stats["iqr"] > 0
    assert len(stats["bins"]) == 5


def test_compute_correlation():
    """Verify Pearson correlation calculation and classification."""
    # Perfect positive correlation
    rows = [
        {"experience": 1, "salary": 50000},
        {"experience": 2, "salary": 60000},
        {"experience": 3, "salary": 70000},
        {"experience": 4, "salary": 80000},
    ]
    res = AnalyticsEngine.compute_correlation(rows, "experience", "salary")
    assert res["coefficient"] == 1.0
    assert res["strength"] == "strong_positive"

    # Insufficient data
    short_rows = [{"x": 1, "y": 2}]
    res_short = AnalyticsEngine.compute_correlation(short_rows, "x", "y")
    assert res_short["strength"] == "insufficient_data"


def test_time_series_trend():
    """Verify growth rate and chronological sorting."""
    rows = [
        {"year": 2023, "revenue": 120.0},
        {"year": 2021, "revenue": 100.0},
        {"year": 2022, "revenue": 110.0},
    ]
    trend = AnalyticsEngine.compute_time_series_trend(rows, "year", "revenue")
    assert trend["first_period"] == "2021"
    assert trend["last_period"] == "2023"
    assert trend["delta_percentage"] == 20.0
    assert trend["trend_direction"] == "up"


def test_anomaly_detection():
    """Detect extreme outlier point."""
    rows = [
        {"emp_id": 1, "salary": 60000},
        {"emp_id": 2, "salary": 62000},
        {"emp_id": 3, "salary": 59000},
        {"emp_id": 4, "salary": 61000},
        {"emp_id": 5, "salary": 60500},
        {"emp_id": 99, "salary": 500000},  # Clear outlier
    ]
    anomalies = AnalyticsEngine.detect_anomalies(rows, "salary", id_col="emp_id")
    assert len(anomalies) >= 1
    assert any(a.identifier == 99 for a in anomalies)


def test_forecast_time_series():
    """Verify time series forecasting outputs observed and projected series with confidence intervals."""
    rows = [
        {"year": "2020", "headcount": 100},
        {"year": "2021", "headcount": 110},
        {"year": "2022", "headcount": 120},
        {"year": "2023", "headcount": 130},
    ]
    forecast = AnalyticsEngine.forecast_time_series(rows, "year", "headcount", horizon=2)
    # 4 historical observed + 2 projected
    assert len(forecast) == 6
    assert forecast[0].status == "observed"
    assert forecast[3].status == "observed"
    assert forecast[4].status == "predicted"
    assert forecast[4].timestamp == "2024"
    assert forecast[4].value > 130
    assert forecast[4].lower_bound is not None
    assert forecast[4].upper_bound is not None
    assert forecast[4].lower_bound <= forecast[4].value <= forecast[4].upper_bound


def test_extract_evidence():
    """Extract verifiable evidence for an analytical claim."""
    rows = [{"year": "2020", "sales": 1000}, {"year": "2024", "sales": 1500}]
    evidence = AnalyticsEngine.extract_evidence("sales", rows, dimension="year")
    assert evidence.metric == "sales"
    assert evidence.baseline == 1000.0
    assert evidence.target == 1500.0
    assert evidence.delta_percentage == 50.0


def test_export_dataset_to_csv():
    """Verify CSV string formatting."""
    rows = [{"name": "Alice", "score": 95}, {"name": "Bob", "score": 88}]
    csv_str = export_dataset_to_csv(["name", "score"], rows)
    assert "name,score" in csv_str
    assert "Alice,95" in csv_str
    assert "Bob,88" in csv_str
