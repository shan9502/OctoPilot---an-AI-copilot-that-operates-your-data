"""Tests for analytics color theme inference and specifications."""

import pytest
from app.analytics.profiler import DataProfiler
from app.analytics.schemas import ChartType, FormattingSpec
from app.analytics.selector import VisualizationSelector


def test_formatting_spec_color_theme_field():
    fmt = FormattingSpec(is_currency=True, color_theme="emerald_growth")
    assert fmt.color_theme == "emerald_growth"
    assert fmt.is_currency is True

    fmt_default = FormattingSpec()
    assert fmt_default.color_theme is None


def test_infer_color_theme_revenue_financial():
    theme = VisualizationSelector._infer_color_theme("total_revenue", ChartType.BAR, "Show monthly revenue")
    assert theme == "emerald_growth"

    theme_profit = VisualizationSelector._infer_color_theme("net_profit", ChartType.LINE, "Profit trends")
    assert theme_profit == "emerald_growth"


def test_infer_color_theme_cost_churn_risk():
    theme_cost = VisualizationSelector._infer_color_theme("total_cost", ChartType.BAR, "Department expenses")
    assert theme_cost == "amber_executive"

    theme_churn = VisualizationSelector._infer_color_theme("churn_rate", ChartType.LINE, "Customer churn analysis")
    assert theme_churn == "amber_executive"


def test_infer_color_theme_traffic_and_geomap():
    theme_geo = VisualizationSelector._infer_color_theme("revenue", ChartType.GEO_MAP, "Regional sales map")
    # Even if revenue, GEO_MAP or regional focus matches oceanic_cyan or emerald_growth
    assert theme_geo in ("emerald_growth", "oceanic_cyan")

    theme_traffic = VisualizationSelector._infer_color_theme("user_sessions", ChartType.TIME_SERIES, "Traffic over time")
    assert theme_traffic == "oceanic_cyan"


def test_infer_color_theme_forecast_and_ai():
    theme_forecast = VisualizationSelector._infer_color_theme("sales", ChartType.LINE, "Sales forecast for next quarter")
    assert theme_forecast == "royal_violet"


def test_infer_color_theme_distributions():
    theme_dist = VisualizationSelector._infer_color_theme("amount", ChartType.HISTOGRAM, "Transaction distribution")
    assert theme_dist == "slate_steel"


def test_infer_color_theme_default_corporate():
    theme_default = VisualizationSelector._infer_color_theme("headcount", ChartType.BAR, "Department employee count")
    assert theme_default == "corporate_indigo"


def test_select_visualization_attaches_color_theme():
    rows = [
        {"department": "Sales", "revenue": 500000},
        {"department": "Engineering", "revenue": 800000},
        {"department": "Marketing", "revenue": 250000},
    ]
    profile = DataProfiler.profile(["department", "revenue"], rows)
    artifact = VisualizationSelector.select_visualization("Show revenue breakdown by department", profile, rows)

    assert artifact is not None
    assert artifact.formatting is not None
    assert artifact.formatting.color_theme == "emerald_growth"
