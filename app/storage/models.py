"""SQLAlchemy ORM models for the platform metadata database (SQLite).

These tables track *information about* connected databases — not the
business data itself.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Column,
    DateTime,
    Enum,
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
    return datetime.now(timezone.utc)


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
    return sessionmaker(bind=engine, expire_on_commit=False)
