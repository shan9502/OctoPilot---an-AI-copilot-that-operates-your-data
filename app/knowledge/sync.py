"""Database onboarding and synchronization pipeline."""

from __future__ import annotations

import hashlib
import json
import platform
from typing import Any

import sqlalchemy

from app.connectors.base import DatabaseConnector
from app.schema.discovery.engine import SchemaDiscoveryEngine
from app.schema.models import DatabaseSchema
from app.storage.repositories import DatabaseKnowledgeRepository, SchemaRepository


def schema_fingerprint(schema: DatabaseSchema) -> str:
    """Stable fingerprint of authoritative database metadata."""
    canonical = json.dumps(schema.model_dump(), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class DatabaseSyncService:
    """Publishes a versioned target-database model into the local agent store."""

    def __init__(
        self,
        discovery: SchemaDiscoveryEngine,
        schema_repo: SchemaRepository,
        knowledge_repo: DatabaseKnowledgeRepository,
    ) -> None:
        self._discovery = discovery
        self._schema_repo = schema_repo
        self._knowledge_repo = knowledge_repo

    def sync(self, connector: DatabaseConnector, connection_id: str, *, sync_type: str = "fast") -> dict[str, Any]:
        if sync_type not in {"fast", "deep"}:
            raise ValueError("sync_type must be 'fast' or 'deep'")
        existing = self._knowledge_repo.get_profile(connection_id)
        before = existing.schema_fingerprint if existing else ""
        run = self._knowledge_repo.start_sync(connection_id, sync_type, before)
        try:
            schema = self._discovery.discover_and_store(connector=connector, connection_id=connection_id)
            snapshot = self._schema_repo.get_latest(connection_id)
            fingerprint = schema_fingerprint(schema)
            changed = fingerprint != before
            self._knowledge_repo.upsert_profile(connection_id, self._make_profile(schema, fingerprint))
            self._knowledge_repo.replace_authoritative_graph(connection_id, snapshot.version, schema.model_dump())
            if sync_type == "deep":
                self._store_safe_inferences(connection_id, schema)
            self._knowledge_repo.finish_sync(
                run.id, status="complete", fingerprint_after=fingerprint,
                entities_discovered=len(schema.entities),
            )
            return {
                "sync_id": run.id,
                "sync_type": sync_type,
                "status": "complete",
                "changed": changed,
                "schema_version": snapshot.version,
                "schema_fingerprint": fingerprint,
                "entities_discovered": len(schema.entities),
            }
        except Exception as exc:
            self._knowledge_repo.finish_sync(run.id, status="error", error=str(exc))
            raise

    @staticmethod
    def _make_profile(schema: DatabaseSchema, fingerprint: str) -> dict[str, Any]:
        metadata = schema.metadata
        return {
            "database_name": schema.database_name,
            "database_type": schema.database_type,
            "database_version": str(metadata.get("database_version", "")),
            "server_version": str(metadata.get("server_version", "")),
            "driver_version": sqlalchemy.__version__,
            "capabilities": ["select", "insert", "update", "delete", "transactions"],
            "features": {
                "namespaces": bool(schema.namespaces),
                "relationships": bool(schema.relationships),
                "local_agent_store": "sqlite",
                "runtime": platform.python_version(),
            },
            "schema_fingerprint": fingerprint,
        }

    def _store_safe_inferences(self, connection_id: str, schema: DatabaseSchema) -> None:
        """Small explainable heuristics; never mutate authoritative schema facts."""
        for entity in schema.entities:
            name = entity.name.lower().rstrip("s").replace("_", " ")
            self._knowledge_repo.add_inference(
                connection_id,
                subject_type="entity",
                subject_name=f"{entity.schema_name}.{entity.name}",
                inference_type="likely_domain_concept",
                value=name,
                confidence=0.45,
                source="name_heuristic",
            )
