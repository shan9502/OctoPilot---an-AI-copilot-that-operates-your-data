"""Service container — dependency injection for the application.

Creates and wires all services on startup so route handlers
receive fully configured objects.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agent.runtime import (
    AutonomousRuntime,
    ModelRegistry,
    default_skill_registry,
    default_tool_registry,
)
from app.capabilities.database import DatabaseCapability
from app.capabilities.safety import ReadAndValidateCapability
from app.capabilities.schema import SchemaCapability
from app.config import Settings
from app.connectors.base import DatabaseConnector
from app.conversation import ConversationService
from app.exceptions import LLMError
from app.execution.validator import SQLValidator
from app.knowledge.service import DatabaseKnowledgeService
from app.knowledge.sync import DatabaseSyncService
from app.llm.base import LLMProvider
from app.llm.gemini import GeminiProvider
from app.llm.groq import GroqProvider
from app.logging import get_logger
from app.schema.discovery.engine import SchemaDiscoveryEngine
from app.schema.retrieval import SchemaRetriever
from app.secrets import CredentialStore
from app.storage.models import init_db
from app.storage.repositories import (
    ApprovalRepository,
    ConnectionRepository,
    ConversationRepository,
    DatabaseKnowledgeRepository,
    ExecutionRepository,
    SchemaRepository,
)

logger = get_logger(__name__)


@dataclass
class Services:
    """Application service container."""

    settings: Settings
    connection_repo: ConnectionRepository
    schema_repo: SchemaRepository
    execution_repo: ExecutionRepository
    llm: LLMProvider
    schema_capability: SchemaCapability
    database_capability: DatabaseCapability
    validator: SQLValidator
    knowledge: DatabaseKnowledgeService
    sync: DatabaseSyncService
    runtime: AutonomousRuntime
    credentials: CredentialStore
    conversations: ConversationService
    approvals: ApprovalRepository
    safety_capability: ReadAndValidateCapability
    # Active connectors keyed by connection_id
    _connectors: dict[str, DatabaseConnector]

    def get_connector(self, connection_id: str) -> DatabaseConnector | None:
        return self._connectors.get(connection_id)

    def register_connector(self, connection_id: str, connector: DatabaseConnector) -> None:
        self._connectors[connection_id] = connector

    def remove_connector(self, connection_id: str) -> None:
        conn = self._connectors.pop(connection_id, None)
        if conn:
            try:
                conn.disconnect()
            except Exception:
                pass

    def get_connection_metadata(self, connection_id: str) -> dict[str, Any]:
        """Return target connection configuration with its password injected ephemerally."""
        import json

        connection = self.connection_repo.get(connection_id)
        metadata = json.loads(connection.connection_metadata)
        metadata["password"] = self.credentials.get_database_password(connection_id)
        return metadata


def create_services(settings: Settings) -> Services:
    """Bootstrap all application services."""
    # 1. Platform metadata DB
    session_factory = init_db(settings.sqlite_db_path)
    connection_repo = ConnectionRepository(session_factory)
    schema_repo = SchemaRepository(session_factory)
    execution_repo = ExecutionRepository(session_factory)
    knowledge_repo = DatabaseKnowledgeRepository(session_factory)
    conversation_repo = ConversationRepository(session_factory)
    approval_repo = ApprovalRepository(session_factory)

    # 2. LLM
    provider = settings.resolved_llm_provider
    if provider == "gemini":
        if not settings.gemini_api_key:
            raise LLMError("GEMINI_API_KEY is not set. Configure it in .env to use Gemini models.")
        llm = GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.llm_model.strip(),
            default_temperature=settings.llm_temperature,
            default_max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )
    else:
        if not settings.groq_api_key:
            raise LLMError("GROQ_API_KEY is not set. Configure it in .env to use Groq models.")
        llm = GroqProvider(
            api_key=settings.groq_api_key,
            model=settings.llm_model.strip(),
            default_temperature=settings.llm_temperature,
            default_max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout,
        )

    # 3. Schema subsystem
    discovery_engine = SchemaDiscoveryEngine(schema_repo)
    retriever = SchemaRetriever()
    schema_capability = SchemaCapability(schema_repo, discovery_engine, retriever)
    knowledge = DatabaseKnowledgeService(knowledge_repo, schema_repo, retriever)
    sync = DatabaseSyncService(discovery_engine, schema_repo, knowledge_repo)

    # 4. Database capability
    database_capability = DatabaseCapability(
        execution_repo,
        query_timeout=settings.query_timeout,
        max_result_rows=settings.max_result_rows,
        require_confirmation=settings.require_confirmation_for_destructive,
    )

    # 5. Validator & Safety
    validator = SQLValidator(dialect="postgres")
    safety_capability = ReadAndValidateCapability(dialect="postgres")
    runtime = AutonomousRuntime(
        knowledge=knowledge,
        models=ModelRegistry(settings.llm_model.strip()),
        skills=default_skill_registry(),
        tools=default_tool_registry(),
    )
    conversations = ConversationService(conversation_repo, llm)

    logger.info("All services initialised")

    return Services(
        settings=settings,
        connection_repo=connection_repo,
        schema_repo=schema_repo,
        execution_repo=execution_repo,
        llm=llm,
        schema_capability=schema_capability,
        database_capability=database_capability,
        validator=validator,
        knowledge=knowledge,
        sync=sync,
        runtime=runtime,
        credentials=CredentialStore(),
        conversations=conversations,
        approvals=approval_repo,
        safety_capability=safety_capability,
        _connectors={},
    )
