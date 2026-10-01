"""Token usage tracking and aggregation across model calls and interactions."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field

from app.api.schemas.api_schemas import (
    InteractionTokenUsage,
    ModelCallUsage,
    TokenUsageDetail,
)
from app.llm.base import LLMResponse


@dataclass
class TokenTracker:
    """Accumulates token usage across all model calls within a single interaction."""

    calls: list[ModelCallUsage] = field(default_factory=list)

    def record(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        total_tokens: int | None = None,
    ) -> None:
        if total_tokens is None:
            total_tokens = input_tokens + output_tokens
        self.calls.append(
            ModelCallUsage(
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
            )
        )

    def get_current_usage(self) -> TokenUsageDetail:
        return TokenUsageDetail(
            input_tokens=sum(c.input_tokens for c in self.calls),
            output_tokens=sum(c.output_tokens for c in self.calls),
            total_tokens=sum(c.total_tokens for c in self.calls),
        )

    def to_interaction_token_usage(
        self,
        conversation_total: TokenUsageDetail | None = None,
    ) -> InteractionTokenUsage:
        return InteractionTokenUsage(
            current_interaction=self.get_current_usage(),
            conversation_total=conversation_total or TokenUsageDetail(),
            model_calls=list(self.calls),
        )


active_token_tracker: ContextVar[TokenTracker | None] = ContextVar(
    "active_token_tracker", default=None
)


def record_response_tokens(response: LLMResponse, default_model: str = "") -> None:
    """Safely register token usage from an LLMResponse into the active token tracker."""
    if getattr(response, "_tokens_recorded", False):
        return
    setattr(response, "_tokens_recorded", True)

    tracker = active_token_tracker.get()
    if tracker is None:
        return

    usage = getattr(response, "usage", {}) or {}
    input_tokens = (
        usage.get("prompt_tokens")
        or usage.get("input_tokens")
        or 0
    )
    output_tokens = (
        usage.get("completion_tokens")
        or usage.get("output_tokens")
        or 0
    )
    total_tokens = (
        usage.get("total_tokens")
        or (input_tokens + output_tokens)
    )

    tracker.record(
        model=getattr(response, "model", None) or default_model,
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
        total_tokens=int(total_tokens),
    )
