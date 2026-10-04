"""Conversation continuity and user-facing approval handling."""

from __future__ import annotations

import json
from typing import Any

from app.llm.base import LLMProvider
from app.storage.models import ConversationModel
from app.storage.repositories import ConversationRepository

SUMMARY_PROMPT = """Update this internal conversation summary for a database assistant.

Keep only durable context needed for the next turn: the user's goal, entities
or records being discussed, changes that succeeded, and any pending approval.
Do not include SQL, database column names, execution logs, or hidden IDs.
Be concise and factual. The summary is internal and will not be shown to users.

Current summary:
{summary}

New user message:
{user_message}

Assistant response:
{assistant_response}
"""


class ConversationService:
    """Manages a persistent conversation and a compact LLM-maintained summary."""

    def __init__(self, repository: ConversationRepository, llm: LLMProvider) -> None:
        self._repository = repository
        self._llm = llm

    def begin(self, connection_id: str, conversation_id: str | None) -> ConversationModel:
        if conversation_id:
            return self._repository.get(conversation_id, connection_id=connection_id)
        return self._repository.create(connection_id)

    def record_user(self, conversation_id: str, message: str) -> None:
        self._repository.add_message(conversation_id, "user", message)

    def get_recent_history(
        self,
        conversation_id: str,
        *,
        exclude_last: bool = True,
        max_messages: int = 6,
    ) -> list[dict[str, str]]:
        """Return the most recent dialogue turns as a list of role/content dicts."""
        messages = list(self._repository.get_messages(conversation_id))
        if exclude_last and messages:
            messages = messages[:-1]
        recent = messages[-max_messages:]
        return [{"role": m.role, "content": m.content} for m in recent]

    def format_recent_dialogue(
        self,
        conversation_id: str,
        *,
        exclude_last: bool = True,
        max_messages: int = 6,
    ) -> str:
        """Format the most recent dialogue turns for LLM prompt injection."""
        history = self.get_recent_history(conversation_id, exclude_last=exclude_last, max_messages=max_messages)
        if not history:
            return ""
        lines = []
        for msg in history:
            speaker = "User" if msg["role"] == "user" else "Assistant"
            lines.append(f"{speaker}: {msg['content']}")
        return "\n".join(lines)

    @staticmethod
    def build_context_string(summary: str | None = None, dialogue: str = "") -> str:
        """Combine persistent summary and recent dialogue into a coherent context block."""
        parts = []
        if summary and summary.strip():
            parts.append(f"Conversation Summary:\n{summary.strip()}")
        if dialogue and dialogue.strip():
            parts.append(f"Recent Dialogue:\n{dialogue.strip()}")
        return "\n\n".join(parts) if parts else "No previous conversation context."

    def complete_turn(
        self,
        conversation: ConversationModel,
        user_message: str,
        assistant_response: str,
        analytics_result: dict[str, Any] | None = None,
    ) -> str:
        """Persist the response and update summary; use a safe fallback on LLM failure."""
        analytics_json = None
        if analytics_result is not None:
            try:
                analytics_json = json.dumps(analytics_result, default=str)
            except Exception:
                analytics_json = None
        self._repository.add_message(
            conversation.id,
            "assistant",
            assistant_response,
            analytics_json=analytics_json,
        )
        prompt = SUMMARY_PROMPT.format(
            summary=conversation.summary or "No previous context.",
            user_message=user_message,
            assistant_response=assistant_response,
        )
        try:
            response = self._llm.generate([
                {"role": "system", "content": "You write precise internal conversation summaries."},
                {"role": "user", "content": prompt},
            ], max_tokens=300)
            from app.llm.tracker import record_response_tokens
            record_response_tokens(response)
            summary = response.content.strip()
            if not summary:
                raise ValueError("Empty conversation summary")
        except Exception:  # noqa: BLE001 - external model failure must not lose chat continuity
            # Conversation persistence cannot be dependent on an external model.
            summary = self._fallback_summary(conversation.summary, user_message, assistant_response)
        self._repository.update_summary(conversation.id, summary)
        conversation.summary = summary
        return summary

    @staticmethod
    def confirmation_decision(message: str) -> str | None:
        """Recognise intentionally short follow-up confirmation messages."""
        normalized = " ".join(message.lower().strip().split()).strip(".!?,")
        affirmative = {
            "yes", "yes please", "yes proceed", "yes go ahead", "yes do it", "yes delete it",
            "confirm", "confirmed", "confirm delete", "confirm deletion", "approve", "approved",
            "go ahead", "proceed", "do it", "sure", "sure thing", "sure go ahead", "ok", "okay",
            "y", "yep", "yeah", "please do", "please proceed",
        }
        negative = {
            "no", "no thanks", "no stop", "cancel", "cancelled", "cancel that", "stop", "abort",
            "don't", "dont", "do not", "do not delete", "don't delete", "n", "nope", "please cancel",
        }
        if normalized in affirmative:
            return "approve"
        if normalized in negative:
            return "cancel"

        # Natural conversational short prefixes
        if normalized.startswith(("yes, ", "yes ", "confirm ", "sure, ", "sure ")) and len(normalized.split()) <= 4:
            return "approve"
        if normalized.startswith(("no, ", "no ", "cancel ", "don't ", "dont ")) and len(normalized.split()) <= 4:
            return "cancel"

        return None

    @staticmethod
    def _fallback_summary(previous: str, user_message: str, assistant_response: str) -> str:
        parts = [part for part in (previous, f"User: {user_message}", f"Assistant: {assistant_response}") if part]
        return " ".join(parts)[-1500:]
