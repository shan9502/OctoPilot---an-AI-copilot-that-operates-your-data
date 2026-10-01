"""Conversation history routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.schemas.api_schemas import (
    ConversationMessageResponse,
    ConversationSummaryResponse,
)
from app.exceptions import ConnectionNotFoundError
from app.services import Services


def create_conversation_routes(services: Services) -> APIRouter:
    """Create conversation history routes bound to the service container."""
    router = APIRouter(prefix="/conversations", tags=["conversations"])

    @router.get("", response_model=list[ConversationSummaryResponse])
    def list_conversations(connection_id: str, limit: int = 50):
        """List past conversations for a connection, newest first."""
        try:
            services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

        limit = min(max(1, limit), 100)
        convs = services.conversations._repository.list_by_connection(
            connection_id, limit=limit
        )
        return [
            ConversationSummaryResponse(
                id=c.id,
                connection_id=c.connection_id,
                summary=c.summary or "",
                total_tokens=c.total_tokens or 0,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in convs
        ]

    @router.get("/{conversation_id}/messages", response_model=list[ConversationMessageResponse])
    def get_conversation_messages(conversation_id: str):
        """Return all messages in a conversation in chronological order."""
        try:
            services.conversations._repository.get(conversation_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Conversation not found")

        msgs = services.conversations._repository.get_messages(conversation_id)
        return [
            ConversationMessageResponse(
                id=m.id,
                conversation_id=m.conversation_id,
                role=m.role,
                content=m.content,
                created_at=m.created_at,
            )
            for m in msgs
        ]

    return router
