"""End-to-End Verification Test Matrix for Analytics & Visualization Upgrade.

Tests all 7 scenarios specified in the requirements:
1. Metric: "How many employees are there?"
2. Distribution: "Show employee salary distribution."
3. Time Series: "How have salaries changed over the last 10 years?"
4. Correlation: "What are the main factors associated with salary?"
5. Prediction: "Predict next year's salary trend."
6. Complete Analysis: "Give me a complete analysis of employee compensation."
7. Fallback Degradation: Malformed or unsupported visualization degrades gracefully to Table.
"""

from __future__ import annotations

from unittest.mock import MagicMock
import pytest

from app.agent.nodes import AgentNodes
from app.agent.state import AgentState
from app.analytics.schemas import (
    AnalyticsStatus,
    ChartType,
)


@pytest.fixture
def mock_nodes():
    """Create AgentNodes instance with mocked services."""
    return AgentNodes(
        llm=MagicMock(),
        decision_llm=MagicMock(),
        smaller_llm=MagicMock(),
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )


def test_scenario_1_single_record_suppresses_analytics(mock_nodes):
    """Scenario 1: Single record or single row results suppress analytical view."""
    # 1. Single scalar / aggregate query (e.g. SELECT count(*)) -> No analytical view
    state: AgentState = {
        "user_request": "How many employees are there?",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["count"],
            "rows": [{"count": 1420}],
            "row_count": 1,
            "duration_ms": 12.5,
        },
    }
    updates = mock_nodes.process_analytics(state)
    assert updates.get("analytics_result") is None

    # 2. Single entity record lookup (e.g. employee lookup) -> No analytical view or KPI widget
    entity_state: AgentState = {
        "user_request": "Tell me about Vishwani Minakawa",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["first_name", "last_name", "hire_date"],
            "rows": [{"first_name": "Vishwani", "last_name": "Minakawa", "hire_date": "1986-04-12"}],
            "row_count": 1,
            "duration_ms": 8.0,
        },
    }
    entity_updates = mock_nodes.process_analytics(entity_state)
    assert entity_updates.get("analytics_result") is None


def test_scenario_2_salary_distribution(mock_nodes):
    """Scenario 2: 'Show employee salary distribution.' -> Histogram + Median KPI."""
    rows = [{"salary": 50000 + i * 2500} for i in range(20)]
    state: AgentState = {
        "user_request": "Show employee salary distribution.",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["salary"],
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": 22.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"

    artifact_types = [a["type"] for a in res["artifacts"]]
    assert "kpi" in artifact_types
    assert "chart" in artifact_types

    chart = next(a for a in res["artifacts"] if a["type"] == "chart")
    assert chart["chart_type"] == ChartType.HISTOGRAM.value
    assert len(res["insights"]) >= 1
    assert "salary" in res["insights"][0]["text"].lower()


def test_scenario_3_time_series_trend(mock_nodes):
    """Scenario 3: 'How have salaries changed over the last 10 years?' -> Line Chart + Delta KPI + Insight."""
    rows = [
        {"year": 2015 + i, "avg_salary": 50000 + i * 2000}
        for i in range(10)
    ]
    state: AgentState = {
        "user_request": "How have salaries changed over the last 10 years?",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["year", "avg_salary"],
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": 18.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"

    chart = next(a for a in res["artifacts"] if a["type"] == "chart")
    assert chart["chart_type"] == ChartType.LINE.value
    assert chart["encoding"]["x"]["field"] == "year"

    kpi = next(a for a in res["artifacts"] if a["type"] == "kpi")
    assert "%" in str(kpi["value"])

    assert len(res["insights"]) >= 1
    insight = res["insights"][0]
    assert insight["evidence"]["metric"] == "avg_salary"
    assert insight["evidence"]["delta_percentage"] is not None


def test_scenario_4_correlation_analysis(mock_nodes):
    """Scenario 4: 'What are the main factors associated with salary?' -> Scatter + Correlation Insight."""
    rows = [
        {"experience_years": i, "salary": 45000 + i * 3500}
        for i in range(1, 15)
    ]
    state: AgentState = {
        "user_request": "What are the main factors associated with salary?",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["experience_years", "salary"],
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": 14.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"

    chart = next(a for a in res["artifacts"] if a["type"] == "chart")
    assert chart["chart_type"] == ChartType.SCATTER.value

    insight = res["insights"][0]
    assert "correlation" in insight["text"].lower()
    assert insight["evidence"]["metric"] == "salary"


def test_scenario_5_prediction_and_forecast(mock_nodes):
    """Scenario 5: 'Predict next year's salary trend.' -> ForecastArtifact + Line Chart."""
    rows = [
        {"year": 2020, "salary": 65000},
        {"year": 2021, "salary": 68000},
        {"year": 2022, "salary": 72000},
        {"year": 2023, "salary": 75000},
    ]
    state: AgentState = {
        "user_request": "Predict next year's salary trend.",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["year", "salary"],
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": 16.5,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"

    forecast = next(a for a in res["artifacts"] if a["type"] == "forecast")
    assert forecast["time_dimension"] == "year"
    assert forecast["measure"] == "salary"

    # Must contain both observed and predicted series points
    statuses = {pt["status"] for pt in forecast["series"]}
    assert "observed" in statuses
    assert "predicted" in statuses

    # Predicted point must have confidence bounds
    pred_pt = next(pt for pt in forecast["series"] if pt["status"] == "predicted")
    assert pred_pt["lower_bound"] is not None
    assert pred_pt["upper_bound"] is not None
    assert pred_pt["lower_bound"] <= pred_pt["value"] <= pred_pt["upper_bound"]


def test_scenario_6_complete_compensation_analysis(mock_nodes):
    """Scenario 6: 'Give me a complete analysis of employee compensation.' -> Composable Dashboard."""
    rows = [
        {"year": 2020, "salary": 60000},
        {"year": 2021, "salary": 62000},
        {"year": 2022, "salary": 64000},
        {"year": 2023, "salary": 68000},
        {"year": 2023, "salary": 450000},  # Clear outlier
    ]
    state: AgentState = {
        "user_request": "Give me a complete analysis of employee compensation.",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["year", "salary"],
            "rows": rows,
            "row_count": len(rows),
            "duration_ms": 25.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"

    types = {a["type"] for a in res["artifacts"]}
    assert "kpi" in types
    assert "chart" in types
    assert "anomaly" in types
    assert len(res["insights"]) >= 1


def test_scenario_7_graceful_degradation_fallback(mock_nodes):
    """Scenario 7: Unsupported or invalid chart specifications automatically degrade to Table."""
    from app.analytics.schemas import (
        AnalyticsResult,
        ChartArtifact,
        ChartEncoding,
        DatasetPayload,
        EncodingField,
    )
    from app.analytics.validator import AnalyticsValidator

    # Malformed chart referencing a non-existent column
    invalid_result = AnalyticsResult(
        dataset=DatasetPayload(columns=["year", "headcount"], rows=[{"year": 2023, "headcount": 50}]),
        artifacts=[
            ChartArtifact(
                title="Invalid Chart",
                chart_type=ChartType.LINE,
                encoding=ChartEncoding(
                    x=EncodingField(field="year"),
                    y=EncodingField(field="missing_column"),
                ),
            )
        ],
    )

    validation = AnalyticsValidator.validate_and_sanitize(invalid_result)
    assert validation.is_valid
    assert validation.sanitized_result.status == AnalyticsStatus.FALLBACK
    # Downscaled to Table
    assert validation.sanitized_result.artifacts[0].type == "table"


def test_scenario_8_analytics_persistence_in_database(tmp_path, mock_nodes):
    """Scenario 8: Analytical data is stored in the database alongside chat history and restored on resume."""
    import json
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from unittest.mock import MagicMock
    from app.storage.models import init_db
    from app.storage.repositories import (
        AnalyticsRepository,
        ConnectionRepository,
        ConversationRepository,
    )
    from app.conversation import ConversationService
    from app.api.routes.conversations import create_conversation_routes

    sf = init_db(str(tmp_path / "scenario_8.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    analytics_repo = AnalyticsRepository(sf)

    conn = conn_repo.create(name="Analytics Corp", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(conn.id)

    # 1. Simulate analytics node processing for multi-row analytical dataset
    state: AgentState = {
        "user_request": "Show headcount by department",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["department", "headcount"],
            "rows": [
                {"department": "Sales", "headcount": 1200},
                {"department": "Engineering", "headcount": 1640},
            ],
            "row_count": 2,
            "duration_ms": 10.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    analytics_res = updates["analytics_result"]
    assert analytics_res is not None

    # 2. Persist turn and analytics record
    conv_service = ConversationService(conv_repo, MagicMock())
    conv_service._llm.generate.return_value = MagicMock(content="Summary: user asked for headcount by department.")
    conv_service.record_user(conv.id, "Show headcount by department")
    conv_service.complete_turn(
        conv,
        "Show headcount by department",
        "Here is the headcount breakdown by department.",
        analytics_result=analytics_res,
    )

    analytics_repo.create(
        connection_id=conn.id,
        conversation_id=conv.id,
        execution_id="exec-e2e-8",
        user_request="Show headcount by department",
        status=analytics_res.get("status", "success"),
        schema_version=analytics_res.get("version", "analytics.v1"),
        analytics_json=json.dumps(analytics_res, default=str),
    )

    # 3. Verify database storage directly
    db_messages = conv_repo.get_messages(conv.id)
    assert len(db_messages) == 2
    assert db_messages[0].role == "user"
    assert db_messages[0].analytics_json is None
    assert db_messages[1].role == "assistant"
    assert db_messages[1].analytics_json is not None
    loaded_analytics = json.loads(db_messages[1].analytics_json)
    assert loaded_analytics["schema_version"] == "analytics.v1"
    assert len(loaded_analytics["artifacts"]) >= 1

    records = analytics_repo.list_by_conversation(conv.id)
    assert len(records) == 1
    assert records[0].execution_id == "exec-e2e-8"

    # 4. Verify API conversation history restoration
    mock_services = MagicMock()
    mock_services.conversations._repository = conv_repo
    mock_services.connection_repo = conn_repo
    mock_services.analytics_repo = analytics_repo

    app = FastAPI()
    app.include_router(create_conversation_routes(mock_services))
    client = TestClient(app)

    # GET /conversations/{id}/messages
    history_resp = client.get(f"/conversations/{conv.id}/messages")
    assert history_resp.status_code == 200
    msgs = history_resp.json()
    assert len(msgs) == 2
    assistant_msg = msgs[1]
    assert assistant_msg["role"] == "assistant"
    assert assistant_msg["analytics_result"] is not None
    assert assistant_msg["analytics_result"]["schema_version"] == "analytics.v1"
    assert len(assistant_msg["analytics_result"]["artifacts"]) >= 1


def test_scenario_9_generic_visualization_pipeline(mock_nodes):
    """Scenario 9: Generic visualization selector selects Funnel and Geo Map automatically."""
    funnel_rows = [
        {"stage": "Applications", "candidates": 800},
        {"stage": "Screens", "candidates": 350},
        {"stage": "Interviews", "candidates": 90},
        {"stage": "Hires", "candidates": 18},
    ]
    state: AgentState = {
        "user_request": "Show the recruiting funnel stages",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["stage", "candidates"],
            "rows": funnel_rows,
            "row_count": len(funnel_rows),
            "duration_ms": 15.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    assert res["status"] == "success"
    chart = next(a for a in res["artifacts"] if a["type"] == "chart")
    assert chart["chart_type"] == ChartType.FUNNEL.value
    assert chart["x_axis"]["field"] == "stage"
    assert chart["y_axis"]["field"] == "candidates"
    assert len(chart["data"]) == 4


def test_scenario_10_gated_visualization_decision(mock_nodes):
    """Scenario 10: Chart generation is selectively gated based on inquiry intent."""
    from app.agent.runtime import AutonomousRuntime
    from app.analytics.profiler import DataProfile

    # 1. Non-visual factual lookup does NOT invoke visualization tools
    profile_simple = DataProfile(columns=["emp_no", "first_name"], row_count=1)
    skills, tools = AutonomousRuntime.match_analytics_capabilities("Who is employee 10001?", profile_simple)
    assert "visualization_skill" not in skills
    assert "chart_generation" not in tools

    # 2. Visual query DOES invoke visualization tools
    geo_rows = [
        {"country": "USA", "revenue": 1000000},
        {"country": "Canada", "revenue": 400000},
    ]
    state: AgentState = {
        "user_request": "Map revenue by country",
        "intent": "analysis",
        "execution_result": {
            "status": "success",
            "columns": ["country", "revenue"],
            "rows": geo_rows,
            "row_count": len(geo_rows),
            "duration_ms": 18.0,
        },
    }
    updates = mock_nodes.process_analytics(state)
    res = updates["analytics_result"]
    chart = next(a for a in res["artifacts"] if a["type"] == "chart")
    assert chart["chart_type"] == ChartType.GEO_MAP.value
    assert "visualization_skill" in updates["selected_skills"]
    assert "chart_generation" in updates["selected_tools"]


