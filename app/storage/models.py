"""SQLAlchemy ORM models for the platform metadata database (SQLite).

These tables track *information about* connected databases — not the
business data itself.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session, relationship, sessionmaker

# ── Base ───────────────────────────────────────────────────────────────────


class Base(DeclarativeBase):
    """Declarative base for all platform metadata models."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid.uuid4().hex


# ── Models ─────────────────────────────────────────────────────────────────


class ConnectionModel(Base):
    """A registered database connection."""

    __tablename__ = "connections"

    id = Column(String(32), primary_key=True, default=_new_id)
    name = Column(String(255), nullable=False)
    database_type = Column(String(50), nullable=False)  # postgresql, mysql, ...
    connection_metadata = Column(Text, nullable=False)  # JSON blob (host, port, db, user — no password at rest)
    status = Column(String(20), nullable=False, default="pending")  # pending | active | error
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    # Relationships
    schemas = relationship("SchemaModel", back_populates="connection", cascade="all, delete-orphan")
    executions = relationship("ExecutionModel", back_populates="connection", cascade="all, delete-orphan")


class SchemaModel(Base):
    """A discovered / imported schema version for a connection."""

    __tablename__ = "schemas"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False, default=1)
    schema_json = Column(Text, nullable=False)  # canonical schema as JSON
    discovery_status = Column(String(20), nullable=False, default="pending")  # pending | complete | error
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    connection = relationship("ConnectionModel", back_populates="schemas")


class ExecutionModel(Base):
    """A single SQL execution record."""

    __tablename__ = "executions"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False)
    user_request = Column(Text, nullable=True)
    generated_sql = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending | success | error
    rows_affected = Column(Integer, nullable=True)
    result_json = Column(Text, nullable=True)  # JSON serialized result
    duration_ms = Column(Float, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    connection = relationship("ConnectionModel", back_populates="executions")


# ── Database intelligence ─────────────────────────────────────────────────
# These records mirror *knowledge about* the target database.  They never
# contain target business rows or connection passwords.


class DatabaseProfileModel(Base):
    """Stable, authoritative identity and capability profile for a target DB."""

    __tablename__ = "database_profiles"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, unique=True)
    database_name = Column(String(255), nullable=False, default="")
    database_type = Column(String(50), nullable=False)
    database_version = Column(String(255), nullable=False, default="")
    server_version = Column(String(255), nullable=False, default="")
    driver_version = Column(String(255), nullable=False, default="")
    capabilities_json = Column(Text, nullable=False, default="[]")
    features_json = Column(Text, nullable=False, default="{}")
    schema_fingerprint = Column(String(64), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class DatabaseSyncRunModel(Base):
    """Audit record for a fast or deep synchronization run."""

    __tablename__ = "database_sync_runs"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False)
    sync_type = Column(String(20), nullable=False)  # fast | deep
    status = Column(String(20), nullable=False, default="running")
    fingerprint_before = Column(String(64), nullable=False, default="")
    fingerprint_after = Column(String(64), nullable=False, default="")
    entities_discovered = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class DatabaseEntityModel(Base):
    """Authoritative, searchable projection of an entity in a schema snapshot."""

    __tablename__ = "database_entities"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    schema_version = Column(Integer, nullable=False)
    namespace = Column(String(255), nullable=False, default="public")
    name = Column(String(255), nullable=False)
    entity_type = Column(String(50), nullable=False, default="table")
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class DatabaseRelationshipModel(Base):
    """Authoritative foreign-key graph edge for a target database."""

    __tablename__ = "database_relationships"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    schema_version = Column(Integer, nullable=False)
    from_entity = Column(String(255), nullable=False)
    from_field = Column(String(255), nullable=False)
    to_entity = Column(String(255), nullable=False)
    to_field = Column(String(255), nullable=False)
    relationship_type = Column(String(50), nullable=False, default="many_to_one")


class DatabaseInferenceModel(Base):
    """Non-authoritative semantic inference, deliberately separate from facts."""

    __tablename__ = "database_inferences"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    subject_type = Column(String(50), nullable=False)  # entity | field | relationship
    subject_name = Column(String(512), nullable=False)
    inference_type = Column(String(100), nullable=False)
    value = Column(Text, nullable=False)
    confidence = Column(Float, nullable=False, default=0.0)
    source = Column(String(50), nullable=False, default="heuristic")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


# ── Conversation and approval state ───────────────────────────────────────


class ConversationModel(Base):
    """Persistent, connection-scoped conversational context for the agent."""

    __tablename__ = "conversations"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    summary = Column(Text, nullable=False, default="")
    total_input_tokens = Column(Integer, nullable=False, default=0)
    total_output_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class ConversationMessageModel(Base):
    """An auditable user/assistant turn; technical traces are stored elsewhere."""

    __tablename__ = "conversation_messages"

    id = Column(String(32), primary_key=True, default=_new_id)
    conversation_id = Column(String(32), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    analytics_json = Column(Text, nullable=True)  # JSON-serialized AnalyticsResult payload
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AnalyticsRecordModel(Base):
    """A durable analytical execution record storing canonical analytics.v1 datasets and artifacts."""

    __tablename__ = "analytics_records"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(32), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True)
    execution_id = Column(String(32), nullable=True)
    user_request = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="success")  # success | partial | fallback | error
    schema_version = Column(String(20), nullable=False, default="analytics.v1")
    analytics_json = Column(Text, nullable=False)  # Canonical analytics.v1 JSON payload
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class ApprovalModel(Base):
    """An exact proposed write awaiting a later explicit user confirmation."""

    __tablename__ = "approvals"

    id = Column(String(32), primary_key=True, default=_new_id)
    connection_id = Column(String(32), ForeignKey("connections.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(String(32), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    proposed_sql = Column(Text, nullable=False)
    user_facing_description = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="pending")  # pending | approved | cancelled | expired | failed
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


# ── Engine & Session ───────────────────────────────────────────────────────


def init_db(db_path: str) -> sessionmaker[Session]:
    """Create the SQLite engine, ensure all tables exist, return a sessionmaker."""
    from pathlib import Path

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        f"sqlite:///{db_path}",
        echo=False,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    # Ensure existing sqlite databases have columns added in newer schema revisions
    with engine.connect() as conn:
        try:
            result = conn.exec_driver_sql("PRAGMA table_info(conversations)")
            existing_cols = {row[1] for row in result.fetchall()}
            if "total_input_tokens" not in existing_cols:
                conn.exec_driver_sql("ALTER TABLE conversations ADD COLUMN total_input_tokens INTEGER NOT NULL DEFAULT 0")
            if "total_output_tokens" not in existing_cols:
                conn.exec_driver_sql("ALTER TABLE conversations ADD COLUMN total_output_tokens INTEGER NOT NULL DEFAULT 0")
            if "total_tokens" not in existing_cols:
                conn.exec_driver_sql("ALTER TABLE conversations ADD COLUMN total_tokens INTEGER NOT NULL DEFAULT 0")

            msg_res = conn.exec_driver_sql("PRAGMA table_info(conversation_messages)")
            msg_cols = {row[1] for row in msg_res.fetchall()}
            if "analytics_json" not in msg_cols:
                conn.exec_driver_sql("ALTER TABLE conversation_messages ADD COLUMN analytics_json TEXT")

            conn.commit()
        except Exception:
            pass

    return sessionmaker(bind=engine, expire_on_commit=False)

