"""Abstract LLM provider interface.

Keeps the rest of the application decoupled from any specific LLM
vendor (Groq, OpenAI, Anthropic, …).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


@dataclass
class LLMResponse:
    """Standardised response envelope from any LLM provider."""

    content: str = ""
    structured: dict[str, Any] | None = None
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)  # prompt_tokens, completion_tokens, total_tokens
    finish_reason: str = ""


class LLMProvider(ABC):
    """Abstract interface for LLM providers."""

    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Send a chat completion request and return the response."""

    @abstractmethod
    def generate_structured(
        self,
        messages: list[dict[str, str]],
        response_model: type[BaseModel],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Send a chat completion requesting JSON conforming to ``response_model``."""

    @property
    def model(self) -> str:
        """Return the model identifier configured for this provider."""
        return getattr(self, "_model", "")
