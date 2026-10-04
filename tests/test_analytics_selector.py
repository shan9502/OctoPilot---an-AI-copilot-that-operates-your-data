"""Comprehensive unit tests for VisualizationSelector and loosely coupled visualization specs."""

from __future__ import annotations

import pytest

from app.analytics.profiler import DataProfile, DataProfiler
from app.analytics.schemas import ChartType
from app.analytics.selector import VisualizationSelector


def test_should_visualize_gating():
    """Gating logic correctly determines whether visualization is needed."""
    # 1. Single record non-measure query should NOT trigger chart
    p1 = DataProfile(columns=["name"], row_count=1, dtypes={"name": "string"})
    assert not VisualizationSelector.should_visualize("Who is the department manager?", p1)

    # 2. Explicit request to avoid visualization
    p2 = DataProfile(columns=["year", "salary"], row_count=5, measures=["salary"], temporal_dimensions=["year"])
    assert not VisualizationSelector.should_visualize("Give me raw data with no chart", p2)

    # 3. Explicit visual keywords trigger visualization
    assert VisualizationSelector.should_visualize("Show a chart of sales", p1)
    assert VisualizationSelector.should_visualize("Plot the trend", p2)

    # 4. Multi-period time series or categorical breakdown triggers visualization
    p3 = DataProfile(
        columns=["dept", "salary"],
        row_count=4,
        measures=["salary"],
        categorical_dimensions=["dept"],
    )
    assert VisualizationSelector.should_visualize("What is the average salary by department?", p3)


def test_funnel_chart_selection():
    """Pipeline or sequential stage requests generate Funnel visualization."""
    rows = [
        {"stage": "Applied", "candidates": 1000},
        {"stage": "Screened", "candidates": 450},
        {"stage": "Interviewed", "candidates": 120},
        {"stage": "Offered", "candidates": 30},
        {"stage": "Hired", "candidates": 25},
    ]
    profile = DataProfiler.profile(columns=["stage", "candidates"], rows=rows)
    spec = VisualizationSelector.select_visualization("Show recruiting pipeline funnel", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.FUNNEL
    assert spec.x_axis.field == "stage"
    assert spec.y_axis.field == "candidates"
    assert len(spec.data) == 5
    assert len(spec.insights) >= 1


def test_geo_map_selection():
    """Geographic inquiries with location columns generate Geo Map visualization."""
    rows = [
        {"country": "USA", "revenue": 5000000},
        {"country": "Germany", "revenue": 3200000},
        {"country": "Japan", "revenue": 2800000},
        {"country": "UK", "revenue": 2100000},
    ]
    profile = DataProfiler.profile(columns=["country", "revenue"], rows=rows)
    spec = VisualizationSelector.select_visualization("Map global revenue distribution", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.GEO_MAP
    assert spec.x_axis.field == "country"
    assert spec.y_axis.field == "revenue"
    assert spec.formatting.is_currency is True


def test_heatmap_selection():
    """Two-dimensional matrix questions produce Heatmap visualization."""
    rows = [
        {"department": "Engineering", "level": "Senior", "count": 45},
        {"department": "Engineering", "level": "Junior", "count": 20},
        {"department": "Sales", "level": "Senior", "count": 15},
        {"department": "Sales", "level": "Junior", "count": 30},
    ]
    profile = DataProfiler.profile(columns=["department", "level", "count"], rows=rows)
    spec = VisualizationSelector.select_visualization("Show density heatmap of staff by department and level", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.HEATMAP
    assert "department" in spec.dimensions
    assert "level" in spec.dimensions
    assert spec.measures == ["count"]


def test_combo_chart_selection():
    """Inquiries comparing multiple measures generate dual-axis Combo charts."""
    rows = [
        {"quarter": "Q1", "headcount": 120, "payroll_cost": 950000},
        {"quarter": "Q2", "headcount": 135, "payroll_cost": 1050000},
        {"quarter": "Q3", "headcount": 150, "payroll_cost": 1200000},
    ]
    profile = DataProfiler.profile(columns=["quarter", "headcount", "payroll_cost"], rows=rows)
    spec = VisualizationSelector.select_visualization("Show combo chart of both headcount and payroll cost", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.COMBO
    assert spec.y2_axis is not None
    assert len(spec.series) == 2
    assert spec.series[0].y_axis_id == "left"
    assert spec.series[1].y_axis_id == "right"


def test_bubble_chart_selection():
    """Three numeric dimensions trigger Bubble visualization."""
    rows = [
        {"experience": 2, "salary": 55000, "projects": 4},
        {"experience": 5, "salary": 85000, "projects": 9},
        {"experience": 8, "salary": 115000, "projects": 14},
    ]
    profile = DataProfiler.profile(columns=["experience", "salary", "projects"], rows=rows)
    spec = VisualizationSelector.select_visualization("Show bubble chart of experience vs salary sized by projects", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.BUBBLE
    assert len(spec.measures) == 3


def test_time_series_dense_brush_selection():
    """Dense time series (> 12 periods) activates Time Series with Brush / Zoom interaction."""
    rows = [
        {"month": f"2023-{m:02d}", "active_users": 1000 + m * 80}
        for m in range(1, 15)
    ]
    profile = DataProfiler.profile(columns=["month", "active_users"], rows=rows)
    spec = VisualizationSelector.select_visualization("Show monthly user growth", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.TIME_SERIES
    assert spec.interactions.brush is True
    assert spec.interactions.zoom_pan is True


def test_horizontal_bar_for_long_labels():
    """Categorical dimensions with long labels select Horizontal Bar for optimal readability."""
    rows = [
        {"position_title": "Senior Cloud Infrastructure Architect", "avg_salary": 145000},
        {"position_title": "Enterprise Strategic Account Director", "avg_salary": 138000},
        {"position_title": "Principal Machine Learning Engineer", "avg_salary": 160000},
    ]
    profile = DataProfiler.profile(columns=["position_title", "avg_salary"], rows=rows)
    spec = VisualizationSelector.select_visualization("Compare salary by position", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.HORIZONTAL_BAR
    assert spec.orientation == "horizontal"


def test_donut_chart_for_composition():
    """Small category share breakdowns select Donut chart."""
    rows = [
        {"subscription": "Free", "users": 1500},
        {"subscription": "Pro", "users": 850},
        {"subscription": "Enterprise", "users": 200},
    ]
    profile = DataProfiler.profile(columns=["subscription", "users"], rows=rows)
    spec = VisualizationSelector.select_visualization("What is the composition of subscription tiers?", profile, rows)

    assert spec is not None
    assert spec.chart_type == ChartType.DONUT
    assert spec.dimensions == ["subscription"]
