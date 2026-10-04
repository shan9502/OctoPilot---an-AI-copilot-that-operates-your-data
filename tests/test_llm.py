"""Tests for LLM providers (Gemini, Groq) and settings resolution."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import pytest
from pydantic import BaseModel, Field

from app.config import Settings
from app.exceptions import LLMError, LLMTimeoutError
from app.llm.base import LLMResponse
from app.llm.gemini import GeminiProvider


class SampleModel(BaseModel):
    intent: str
    explanation: str = ""
    tables: list[str] = Field(default_factory=list)


def test_settings_provider_resolution():
    # 1. Explicit Gemini
    s1 = Settings(llm_provider="gemini", gemini_api_key="gk", groq_api_key="gq")
    assert s1.resolved_llm_provider == "gemini"

    # 2. Explicit Groq
    s2 = Settings(llm_provider="groq", gemini_api_key="gk", groq_api_key="gq")
    assert s2.resolved_llm_provider == "groq"

    # 3. Auto with Gemini model name
    s3 = Settings(llm_provider="auto", llm_model=" gemini-3.8-flash ", gemini_api_key="gk")
    assert s3.llm_model == "gemini-3.8-flash"
    assert s3.resolved_llm_provider == "gemini"

    # 4. Auto with only gemini_api_key
    s4 = Settings(llm_provider="auto", llm_model="custom-model", gemini_api_key="gk", groq_api_key="")
    assert s4.resolved_llm_provider == "gemini"

    # 5. Auto with only groq_api_key
    s5 = Settings(llm_provider="auto", llm_model="custom-model", gemini_api_key="", groq_api_key="gq")
    assert s5.resolved_llm_provider == "groq"


def test_gemini_provider_requires_api_key():
    with pytest.raises(LLMError, match="GEMINI_API_KEY is required"):
        GeminiProvider(api_key="")


def test_gemini_prepare_contents_and_system():
    with patch("google.genai.Client"):
        provider = GeminiProvider(api_key="test-key", model="gemini-3.8-flash")

    messages = [
        {"role": "system", "content": "System prompt 1"},
        {"role": "system", "content": "System prompt 2"},
        {"role": "user", "content": "User question"},
        {"role": "assistant", "content": "Assistant answer"},
    ]

    contents, system_instruction = provider._prepare_contents_and_system(messages)
    assert system_instruction == "System prompt 1\n\nSystem prompt 2"
    assert len(contents) == 2
    assert contents[0].role == "user"
    assert contents[0].parts[0].text == "User question"
    assert contents[1].role == "model"
    assert contents[1].parts[0].text == "Assistant answer"


def test_gemini_generate_success():
    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        mock_resp = MagicMock()
        mock_resp.text = "Hello from Gemini"
        mock_resp.usage_metadata.prompt_token_count = 12
        mock_resp.usage_metadata.candidates_token_count = 8
        mock_resp.usage_metadata.total_token_count = 20
        candidate_mock = MagicMock()
        candidate_mock.finish_reason = "STOP"
        mock_resp.candidates = [candidate_mock]

        mock_client.models.generate_content.return_value = mock_resp

        provider = GeminiProvider(api_key="test-key", model="gemini-3.8-flash")
        res = provider.generate([{"role": "user", "content": "Hi"}])

        assert isinstance(res, LLMResponse)
        assert res.content == "Hello from Gemini"
        assert res.model == "gemini-3.8-flash"
        assert res.usage["total_tokens"] == 20
        assert res.finish_reason == "STOP"


def test_gemini_generate_structured_success():
    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client

        mock_resp = MagicMock()
        mock_resp.text = '```json\n{"intent": "read", "explanation": "Reading data", "tables": ["users"]}\n```'
        mock_resp.usage_metadata.prompt_token_count = 15
        mock_resp.usage_metadata.candidates_token_count = 25
        mock_resp.usage_metadata.total_token_count = 40
        mock_resp.candidates = []

        mock_client.models.generate_content.return_value = mock_resp

        provider = GeminiProvider(api_key="test-key", model="gemini-3.8-flash")
        res = provider.generate_structured(
            [
                {"role": "system", "content": "You are a DB helper"},
                {"role": "user", "content": "Select users"},
            ],
            response_model=SampleModel,
        )

        assert res.structured is not None
        assert res.structured["intent"] == "read"
        assert res.structured["tables"] == ["users"]


def test_gemini_timeout_handling():
    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.models.generate_content.side_effect = Exception("Request timed out after 30s")

        provider = GeminiProvider(api_key="test-key", model="gemini-3.8-flash", max_retries=0)
        with pytest.raises(LLMTimeoutError, match="timed out"):
            provider.generate([{"role": "user", "content": "Hi"}])


def test_multi_model_settings_resolution():
    # 1. Custom decision and smaller models with whitespace
    s = Settings(
        gemini_api_key="gk",
        llm_model=" gemini-3.8-flash ",
        decision_model=" gemini-3.5-flash-lite ",
        smaller_llm_model=" gemini-3.5-flash-lite ",
    )
    assert s.llm_model == "gemini-3.8-flash"
    assert s.decision_model == "gemini-3.5-flash-lite"
    assert s.smaller_llm_model == "gemini-3.5-flash-lite"
    assert s.resolved_decision_model == "gemini-3.5-flash-lite"
    assert s.resolved_smaller_llm_model == "gemini-3.5-flash-lite"

    # 2. Defaults fallback to llm_model
    s_default = Settings(gemini_api_key="gk", llm_model="gemini-3.8-flash", decision_model="", smaller_llm_model="")
    assert s_default.resolved_decision_model == "gemini-3.8-flash"
    assert s_default.resolved_smaller_llm_model == "gemini-3.8-flash"

    # 3. Provider resolution per model
    assert s.resolve_provider_for_model("gemini-3.5-flash-lite") == "gemini"
    assert s.resolve_provider_for_model("qwen/qwen3.8-27b") == "groq"
    assert s.resolve_provider_for_model("openai/gpt-oss-120b") == "groq"


def test_model_registry_role_mapping():
    from app.agent.runtime import ModelRegistry

    registry = ModelRegistry(
        default_model="gemini-3.8-flash",
        decision_model="gemini-3.5-flash-lite",
        smaller_model="gemini-3.5-flash-lite",
    )
    # Decision roles
    assert registry.get("DECISION_MODEL").model == "gemini-3.5-flash-lite"
    assert registry.get("TOOL_SELECTION_MODEL").model == "gemini-3.5-flash-lite"
    assert registry.get("INTENT_MODEL").model == "gemini-3.5-flash-lite"

    # Smaller / summarization roles
    assert registry.get("FAST_MODEL").model == "gemini-3.5-flash-lite"
    assert registry.get("MEMORY_MODEL").model == "gemini-3.5-flash-lite"
    assert registry.get("SUMMARIZATION_MODEL").model == "gemini-3.5-flash-lite"

    # Primary reasoning roles
    assert registry.get("REASONING_MODEL").model == "gemini-3.8-flash"
    assert registry.get("PLANNING_MODEL").model == "gemini-3.8-flash"
    assert registry.get("SQL_MODEL").model == "gemini-3.8-flash"
    assert registry.get("RESPONSE_MODEL").model == "gemini-3.8-flash"


def test_services_multi_model_instantiation(tmp_path):
    from app.services import create_services

    settings = Settings(
        gemini_api_key="gk_test",
        llm_model="gemini-3.8-flash",
        decision_model="gemini-3.5-flash-lite",
        smaller_llm_model="gemini-3.5-flash-lite",
        sqlite_db_path=str(tmp_path / "test.db"),
    )
    with patch("google.genai.Client"):
        services = create_services(settings)
        assert services.llm.model == "gemini-3.8-flash"
        assert services.decision_llm.model == "gemini-3.5-flash-lite"
        assert services.smaller_llm.model == "gemini-3.5-flash-lite"
        assert services.get_llm("decision").model == "gemini-3.5-flash-lite"
        assert services.get_llm("summarization").model == "gemini-3.5-flash-lite"
        assert services.get_llm("primary").model == "gemini-3.8-flash"


def test_agent_nodes_delegates_to_decision_and_primary_models():
    from app.agent.nodes import AgentNodes

    mock_decision_llm = MagicMock()
    mock_decision_llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={
            "intent": "read",
            "explanation": "Looking up records",
            "target_entities": ["employees"],
            "selected_tools": ["query_database"],
            "ambiguities": [],
        },
        model="gemini-3.5-flash-lite",
    )

    mock_primary_llm = MagicMock()
    mock_primary_llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={"sql": "SELECT * FROM employees LIMIT 5;", "explanation": "Retrieve 5 employees"},
        model="gemini-3.8-flash",
    )
    mock_primary_llm.generate.return_value = LLMResponse(
        content="Here are the employees.",
        model="gemini-3.8-flash",
    )

    nodes = AgentNodes(
        llm=mock_primary_llm,
        decision_llm=mock_decision_llm,
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )

    # 1. Intent classification MUST use decision_llm
    intent_res = nodes.understand_intent({
        "connection_id": "c1",
        "user_request": "show employees",
        "schema_context": "",
    })
    assert mock_decision_llm.generate_structured.called
    assert not mock_primary_llm.generate_structured.called
    assert intent_res["intent"] == "read"
    assert intent_res["selected_tools"] == ["query_database"]

    # 2. SQL generation MUST use primary_llm
    nodes.generate_sql({
        "connection_id": "c1",
        "user_request": "show employees",
        "schema_context": "",
        "intent": "read",
    })
    assert mock_primary_llm.generate_structured.called

    # 3. Response generation MUST use primary_llm
    resp_res = nodes.generate_response({
        "user_request": "show employees",
        "generated_sql": "SELECT 1;",
        "intent": "read",
        "execution_result": {"status": "success", "rows": []},
    })
    assert mock_primary_llm.generate.called
    assert resp_res["final_response"] == "Here are the employees."

