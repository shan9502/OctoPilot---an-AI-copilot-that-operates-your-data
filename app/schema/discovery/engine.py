"""Schema discovery engine.

Orchestrates connector-level introspection, validation, and persistence
into the platform metadata store.
"""

from __future__ import annotations

import json

from app.connectors.base import DatabaseConnector
from app.exceptions import SchemaDiscoveryError
from app.logging import get_logger
from app.schema.models import DatabaseSchema
from app.storage.repositories import SchemaRepository

logger = get_logger(__name__)


class SchemaDiscoveryEngine:
    """Runs schema discovery against a connected database and persists results."""

    def __init__(self, schema_repo: SchemaRepository) -> None:
        self._schema_repo = schema_repo

    def discover_and_store(
        self,
        *,
        connector: DatabaseConnector,
        connection_id: str,
    ) -> DatabaseSchema:
        """Run full discovery, validate, persist, and return the canonical schema."""
        try:
            logger.info("Running discovery for connection %s …", connection_id)
            schema = connector.discover_schema()

            # Validate
            if not schema.entities:
                logger.warning("Discovery returned zero entities for %s", connection_id)

            # Persist as a new version
            self._schema_repo.save(
                connection_id=connection_id,
                schema_json=schema.model_dump(),
                discovery_status="complete",
            )
            logger.info(
                "Stored schema v? for %s (%d entities)",
                connection_id,
                len(schema.entities),
            )
            return schema

        except Exception as exc:
            # Record error version
            self._schema_repo.save(
                connection_id=connection_id,
                schema_json={"error": str(exc)},
                discovery_status="error",
            )
            raise SchemaDiscoveryError(f"Discovery failed: {exc}") from exc

    def get_schema(self, connection_id: str) -> DatabaseSchema:
        """Load the latest schema version from storage."""
        model = self._schema_repo.get_latest(connection_id)
        return DatabaseSchema.model_validate(json.loads(model.schema_json))
