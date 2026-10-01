"""Gemini LLM provider implementation.

Uses the official google-genai SDK to call Gemini models
(gemini-3.8-flash, gemini-2.5-flash, etc.).
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel

from app.agent.observer import observer
from app.exceptions import LLMError, LLMTimeoutError
from app.llm.base import LLMProvider, LLMResponse
from app.logging import get_logger

logger = get_logger(__name__)


class GeminiProvider(LLMProvider):
    """Concrete LLM provider backed by Google GenAI (Gemini) API."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "gemini-3.8-flash",
        default_temperature: float = 0.0,
        default_max_tokens: int = 4096,
        timeout: int = 30,
        max_retries: int = 3,
    ) -> None:
        if not api_key:
            raise LLMError("GEMINI_API_KEY is required for GeminiProvider")

        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model.strip()
        self._default_temperature = default_temperature
        self._default_max_tokens = default_max_tokens
        self._timeout = timeout
        self._max_retries = max_retries
        logger.info("GeminiProvider initialised with model=%s", self._model)

    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return self._call(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_model=None,
        )

    def generate_structured(
        self,
        messages: list[dict[str, str]],
        response_model: type[BaseModel],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        return self._call(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            response_model=response_model,
        )

    def _prepare_contents_and_system(
        self, messages: list[dict[str, str]]
    ) -> tuple[list[Any], str | None]:
        from google.genai import types

        system_parts: list[str] = []
        contents: list[types.Content] = []

        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "system":
                if content:
                    system_parts.append(content)
            else:
                mapped_role = "model" if role in ("assistant", "model") else "user"
                contents.append(
                    types.Content(
                        role=mapped_role,
                        parts=[types.Part.from_text(text=content)],
                    )
                )

        if not contents and system_parts:
            # If only system messages were passed, treat the last one as prompt
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=system_parts[-1])],
                )
            )
            system_parts = system_parts[:-1]

        system_instruction = "\n\n".join(system_parts) if system_parts else None
        return contents, system_instruction

    def _call(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None,
        max_tokens: int | None,
        response_model: type[BaseModel] | None,
    ) -> LLMResponse:
        from google.genai import types

        contents, system_instruction = self._prepare_contents_and_system(messages)
        temp = temperature if temperature is not None else self._default_temperature
        tokens = max_tokens if max_tokens is not None else self._default_max_tokens

        config_kwargs: dict[str, Any] = {
            "temperature": temp,
            "max_output_tokens": tokens,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction

        if response_model is not None:
            config_kwargs["response_mime_type"] = "application/json"
            config_kwargs["response_schema"] = response_model

        config = types.GenerateContentConfig(**config_kwargs)

        start = time.perf_counter()
        last_exc: Exception | None = None
        response = None

        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                )
                break
            except Exception as exc:
                last_exc = exc
                err_msg = str(exc)
                is_transient = any(
                    code in err_msg
                    for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "temporar")
                )
                if is_transient and attempt < self._max_retries:
                    sleep_sec = 2 ** attempt
                    observer.log_retry(
                        node="gemini_call",
                        attempt=attempt + 1,
                        max_attempts=self._max_retries + 1,
                        reason=err_msg,
                    )
                    logger.warning(
                        "Gemini transient error on attempt %d/%d: %s. Retrying in %ds...",
                        attempt + 1,
                        self._max_retries + 1,
                        err_msg,
                        sleep_sec,
                    )
                    time.sleep(sleep_sec)
                    continue

                elapsed_err_ms = (time.perf_counter() - start) * 1000
                observer.log_model_call(
                    provider="gemini",
                    model=self._model,
                    call_type="structured" if response_model is not None else "generate",
                    latency_ms=elapsed_err_ms,
                    status="error",
                    error=err_msg,
                )
                if "timeout" in err_msg.lower() or "timed out" in err_msg.lower():
                    raise LLMTimeoutError(f"Gemini request timed out: {err_msg}") from exc
                raise LLMError(f"Gemini API error: {err_msg}") from exc

        if response is None:
            raise LLMError(f"Gemini API returned no response: {last_exc}")

        elapsed_ms = (time.perf_counter() - start) * 1000
        raw_content = response.text or ""

        usage = {}
        if response.usage_metadata:
            usage = {
                "prompt_tokens": response.usage_metadata.prompt_token_count or 0,
                "completion_tokens": response.usage_metadata.candidates_token_count or 0,
                "total_tokens": response.usage_metadata.total_token_count or 0,
            }

        finish_reason = ""
        if response.candidates and len(response.candidates) > 0:
            cand = response.candidates[0]
            finish_reason = str(getattr(cand, "finish_reason", "") or "")

        llm_res = LLMResponse(
            content=raw_content,
            model=self._model,
            finish_reason=finish_reason,
            usage=usage,
        )

        if response_model is not None:
            cleaned = raw_content.strip()
            cleaned = cleaned.removeprefix("```json")
            cleaned = cleaned.removeprefix("```")
            cleaned = cleaned.removesuffix("```")
            cleaned = cleaned.strip()

            try:
                parsed = json.loads(cleaned)
                validated = response_model.model_validate(parsed)
                llm_res.structured = validated.model_dump()
            except Exception as exc:
                logger.warning("Structured output validation failed: %s", exc)
                llm_res.structured = {"raw": raw_content, "error": str(exc)}

        observer.log_model_call(
            provider="gemini",
            model=self._model,
            call_type="structured" if response_model is not None else "generate",
            latency_ms=elapsed_ms,
            status="ok",
            total_tokens=llm_res.usage.get("total_tokens", 0),
        )
        from app.llm.tracker import record_response_tokens
        record_response_tokens(llm_res, default_model=self._model)
        return llm_res

