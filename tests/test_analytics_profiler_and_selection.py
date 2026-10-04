"""Tests for DataProfiler and autonomous analytics capability matching."""

from __future__ import annotations

import pytest

from app.agent.runtime import AutonomousRuntime, default_skill_registry, default_tool_registry
from app.analytics.profiler import DataProfiler


def test_data_profiler_temporal_and_numeric():
    """DataProfiler detects temporal columns and numeric measures correctly."""
    rows = [
        {"year": 2020, "department": "Sales", "avg_salary": 65000.50, "headcount": 12},
        {"year": 2021, "department": "Sales", "avg_salary": 70000.00, "headcount": 14},
        {"year": 2022, "department": "Sales", "avg_salary": 74500.00, "headcount": 18},
    ]
    profile = DataProfiler.profile(columns=["year", "department", "avg_salary", "headcount"], rows=rows)

    assert profile.row_count == 3
    assert "year" in profile.temporal_dimensions
    assert "avg_salary" in profile.measures
    assert "headcount" in profile.measures
    assert "department" in profile.categorical_dimensions
    assert profile.has_time_dimension
    assert profile.has_numeric_measure
    assert profile.has_multiple_measures


def test_data_profiler_single_metric():
    """DataProfiler recognizes single metric outputs (e.g. SELECT count(*))."""
    rows = [{"count": 42}]
    profile = DataProfiler.profile(columns=["count"], rows=rows)
    assert profile.is_single_metric
    assert not profile.has_time_dimension


def test_autonomous_capability_matching_scenarios():
    """Verify autonomous selection for all 6 canonical prompt examples."""

    # 1. Metric: "How many employees are there?"
    skills1, tools1 = AutonomousRuntime.match_analytics_capabilities("How many employees are there?")
    assert "data_analysis_skill" in skills1
    assert "query_data" in tools1
    assert "aggregate_data" in tools1

    # 2. Distribution: "Show employee salary distribution."
    skills2, tools2 = AutonomousRuntime.match_analytics_capabilities("Show employee salary distribution.")
    assert "statistical_analysis_skill" in skills2
    assert "visualization_skill" in skills2
    assert "statistical_analysis" in tools2

    # 3. Time Series: "How have salaries changed over the last 10 years?"
    skills3, tools3 = AutonomousRuntime.match_analytics_capabilities("How have salaries changed over the last 10 years?")
    assert "data_analysis_skill" in skills3
    assert "time_series_analysis" in tools3

    # 4. Factors / Correlation: "What are the main factors associated with salary?"
    skills4, tools4 = AutonomousRuntime.match_analytics_capabilities("What are the main factors associated with salary?")
    assert "statistical_analysis_skill" in skills4
    assert "correlation_analysis" in tools4

    # 5. Prediction: "Predict next year's salary trend."
    skills5, tools5 = AutonomousRuntime.match_analytics_capabilities("Predict next year's salary trend.")
    assert "forecasting_skill" in skills5
    assert "forecasting_prediction" in tools5
    assert "time_series_analysis" in tools5

    # 6. Complete Analysis: "Give me a complete analysis of employee compensation."
    skills6, tools6 = AutonomousRuntime.match_analytics_capabilities("Give me a complete analysis of employee compensation.")
    assert "dashboard_skill" in skills6
    assert "anomaly_detection" in tools6
    assert "statistical_analysis" in tools6


def test_registered_skills_and_tools_metadata():
    """Ensure all default skills and tools contain metadata."""
    skills = default_skill_registry()
    tools = default_tool_registry()

    forecasting_skill = skills.get("forecasting_skill")
    assert forecasting_skill is not None
    assert "temporal_dimension" in forecasting_skill.requires
    assert "forecast" in forecasting_skill.supports

    forecast_tool = tools.get("forecasting_prediction")
    assert forecast_tool is not None
    assert forecast_tool.category == "analytics"
