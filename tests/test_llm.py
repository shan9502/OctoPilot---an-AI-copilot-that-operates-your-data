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
