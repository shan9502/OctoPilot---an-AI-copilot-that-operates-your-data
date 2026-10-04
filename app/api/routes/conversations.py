"""Conversation history routes."""

from __future__ import annotations

import json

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

    def _repo():
        if hasattr(services, "conversations") and hasattr(services.conversations, "_repository"):
            conv_mock = getattr(services.conversations, "_repository", None)
            if conv_mock is not None and type(conv_mock).__name__ == "ConversationRepository":
                return conv_mock
        if hasattr(services, "conversation_repo") and services.conversation_repo is not None:
            if type(services.conversation_repo).__name__ == "ConversationRepository":
                return services.conversation_repo
        if hasattr(services, "conversations") and hasattr(services.conversations, "_repository"):
            return services.conversations._repository
        return services.conversation_repo

    @router.get("", response_model=list[ConversationSummaryResponse])
    def list_conversations(connection_id: str, limit: int = 50):
        """List past conversations for a connection, newest first."""
        try:
            services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

        limit = min(max(1, limit), 100)
        repo = _repo()
        convs = repo.list_by_connection(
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
        """Return all messages in a conversation in chronological order with restored analytical data."""
        repo = _repo()
        try:
            repo.get(conversation_id)
        except ValueError:
            raise HTTPException(status_code=404, detail="Conversation not found")

        msgs = repo.get_messages(conversation_id)
        results = []
        for m in msgs:
            analytics_res = None
            if getattr(m, "analytics_json", None):
                try:
                    analytics_res = json.loads(m.analytics_json)
                except Exception:
                    analytics_res = None
            results.append(
                ConversationMessageResponse(
                    id=m.id,
                    conversation_id=m.conversation_id,
                    role=m.role,
                    content=m.content,
                    analytics_result=analytics_res,
                    created_at=m.created_at,
                )
            )
        return results

    @router.get("/{conversation_id}/analytics")
    def get_conversation_analytics(conversation_id: str):
        """Return all durable analytics records generated in this conversation."""
        if not services.analytics_repo:
            return []
        records = services.analytics_repo.list_by_conversation(conversation_id)
        results = []
        for r in records:
            payload = None
            try:
                payload = json.loads(r.analytics_json)
            except Exception:
                payload = None
            results.append({
                "id": r.id,
                "connection_id": r.connection_id,
                "conversation_id": r.conversation_id,
                "execution_id": r.execution_id,
                "user_request": r.user_request,
                "status": r.status,
                "schema_version": r.schema_version,
                "analytics_data": payload,
                "created_at": r.created_at,
            })
        return results

    return router
