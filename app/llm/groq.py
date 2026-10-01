"""Groq LLM provider implementation.

Uses the official Groq SDK to call GPT-OSS-120B and other models
hosted on the Groq platform.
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


class GroqProvider(LLMProvider):
    """Concrete LLM provider backed by the Groq API."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "openai/gpt-oss-120b",
        default_temperature: float = 0.0,
        default_max_tokens: int = 4096,
        timeout: int = 30,
        max_retries: int = 2,
    ) -> None:
        from groq import Groq

        self._client = Groq(api_key=api_key, timeout=timeout, max_retries=max_retries)
        self._model = model
        self._default_temperature = default_temperature
        self._default_max_tokens = default_max_tokens
        logger.info("GroqProvider initialised with model=%s", model)

    # ── Public API ─────────────────────────────────────────────────────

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
            json_mode=False,
        )

    def generate_structured(
        self,
        messages: list[dict[str, str]],
        response_model: type[BaseModel],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Request JSON output conforming to a Pydantic model.

        Strategy: we add a system instruction requesting JSON matching the
        model's schema, enable `response_format={"type": "json_object"}`,
        then validate the returned JSON with Pydantic.
        """
        schema_text = json.dumps(response_model.model_json_schema(), indent=2)
        json_instruction = {
            "role": "system",
            "content": (
                "You MUST respond with valid JSON matching this schema:\n"
                f"```json\n{schema_text}\n```\n"
                "Do NOT include any text outside the JSON object."
            ),
        }
        augmented = [json_instruction] + list(messages)

        response = self._call(
            augmented,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=True,
        )

        # Parse & validate
        try:
            parsed = json.loads(response.content)
            validated = response_model.model_validate(parsed)
            response.structured = validated.model_dump()
        except Exception as exc:
            logger.warning("Structured output validation failed: %s", exc)
            response.structured = {"raw": response.content, "error": str(exc)}

        return response

    # ── Internals ──────────────────────────────────────────────────────

    def _call(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None,
        max_tokens: int | None,
        json_mode: bool,
    ) -> LLMResponse:
        temp = temperature if temperature is not None else self._default_temperature
        tokens = max_tokens if max_tokens is not None else self._default_max_tokens

        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temp,
            "max_tokens": tokens,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        start = time.perf_counter()
        try:
            completion = self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            elapsed_err_ms = (time.perf_counter() - start) * 1000
            err = str(exc)
            observer.log_model_call(
                provider="groq",
                model=self._model,
                call_type="structured" if json_mode else "generate",
                latency_ms=elapsed_err_ms,
                status="error",
                error=err,
            )
            if "timeout" in err.lower():
                raise LLMTimeoutError(f"Groq request timed out: {err}") from exc
            raise LLMError(f"Groq API error: {err}") from exc

        elapsed_ms = (time.perf_counter() - start) * 1000
        choice = completion.choices[0]
        usage = completion.usage

        response = LLMResponse(
            content=choice.message.content or "",
            model=completion.model,
            finish_reason=choice.finish_reason or "",
            usage={
                "prompt_tokens": usage.prompt_tokens if usage else 0,
                "completion_tokens": usage.completion_tokens if usage else 0,
                "total_tokens": usage.total_tokens if usage else 0,
            },
        )
        observer.log_model_call(
            provider="groq",
            model=self._model,
            call_type="structured" if json_mode else "generate",
            latency_ms=elapsed_ms,
            status="ok",
            total_tokens=response.usage.get("total_tokens", 0),
        )
        from app.llm.tracker import record_response_tokens
        record_response_tokens(response, default_model=self._model)
        return response
