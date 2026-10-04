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
    AnalyticsRepository,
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
    conversation_repo: ConversationRepository
    schema_repo: SchemaRepository
    execution_repo: ExecutionRepository
    llm: LLMProvider  # Primary model (LLM_MODEL) for SQL generation, response generation, higher tasks
    decision_llm: LLMProvider  # Decision model (DECISION_MODEL) for intent classification & tool selections
    smaller_llm: LLMProvider  # Smaller model (SMALLER_LLM_MODEL) for conversation summarization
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
    analytics_repo: AnalyticsRepository | None = None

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

    def get_llm(self, role_or_model: str = "primary") -> LLMProvider:
        """Retrieve an LLM provider for a specific role or arbitrary model name."""
        role_clean = role_or_model.lower().strip()
        if role_clean in ("decision", "intent", "tool", "tool_selection"):
            return self.decision_llm
        if role_clean in ("smaller", "summary", "summarization", "fast", "memory"):
            return self.smaller_llm
        if role_clean in ("primary", "sql", "response", "reasoning", "planning"):
            return self.llm
        return create_llm_provider(self.settings, role_or_model)


def create_llm_provider(
    settings: Settings,
    model: str | None = None,
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout: int | None = None,
) -> LLMProvider:
    """Instantiate the appropriate LLM provider for a specific model name."""
    model_name = (model or settings.llm_model).strip()
    provider_name = settings.resolve_provider_for_model(model_name)
    temp = temperature if temperature is not None else settings.llm_temperature
    tokens = max_tokens if max_tokens is not None else settings.llm_max_tokens
    t_out = timeout if timeout is not None else settings.llm_timeout

    if provider_name == "gemini":
        if not settings.gemini_api_key:
            raise LLMError(f"GEMINI_API_KEY is not set. Configure it in .env to use Gemini model '{model_name}'.")
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=model_name,
            default_temperature=temp,
            default_max_tokens=tokens,
            timeout=t_out,
        )
    else:
        if not settings.groq_api_key:
            raise LLMError(f"GROQ_API_KEY is not set. Configure it in .env to use Groq model '{model_name}'.")
        return GroqProvider(
            api_key=settings.groq_api_key,
            model=model_name,
            default_temperature=temp,
            default_max_tokens=tokens,
            timeout=t_out,
        )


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
    analytics_repo = AnalyticsRepository(session_factory)

    # 2. Multi-Model LLM Configuration
    # Primary model (LLM_MODEL): SQL generation, response generation, higher tasks
    # Decision model (DECISION_MODEL): Intent classification, tool selection
    # Smaller model (SMALLER_LLM_MODEL): Conversation summarization, smaller tasks
    primary_model = settings.llm_model.strip()
    decision_model = settings.resolved_decision_model
    smaller_model = settings.resolved_smaller_llm_model

    primary_llm = create_llm_provider(settings, primary_model)

    if (
        decision_model == primary_model
        and settings.resolve_provider_for_model(decision_model) == settings.resolve_provider_for_model(primary_model)
    ):
        decision_llm = primary_llm
    else:
        decision_llm = create_llm_provider(settings, decision_model)

    if (
        smaller_model == primary_model
        and settings.resolve_provider_for_model(smaller_model) == settings.resolve_provider_for_model(primary_model)
    ):
        smaller_llm = primary_llm
    elif (
        smaller_model == decision_model
        and settings.resolve_provider_for_model(smaller_model) == settings.resolve_provider_for_model(decision_model)
    ):
        smaller_llm = decision_llm
    else:
        smaller_llm = create_llm_provider(settings, smaller_model)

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

    # 5. Validator, Safety & Autonomous Runtime
    validator = SQLValidator(dialect="postgres")
    safety_capability = ReadAndValidateCapability(dialect="postgres")
    models_registry = ModelRegistry(
        default_model=primary_model,
        decision_model=decision_model,
        smaller_model=smaller_model,
    )
    runtime = AutonomousRuntime(
        knowledge=knowledge,
        models=models_registry,
        skills=default_skill_registry(),
        tools=default_tool_registry(),
        decision_llm=decision_llm,
    )
    conversations = ConversationService(conversation_repo, smaller_llm)

    logger.info(
        "All services initialised with models: primary=%s, decision=%s, smaller=%s",
        primary_model,
        decision_model,
        smaller_model,
    )

    return Services(
        settings=settings,
        connection_repo=connection_repo,
        conversation_repo=conversation_repo,
        schema_repo=schema_repo,
        execution_repo=execution_repo,
        llm=primary_llm,
        decision_llm=decision_llm,
        smaller_llm=smaller_llm,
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
        analytics_repo=analytics_repo,
    )
