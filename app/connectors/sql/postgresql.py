"""PostgreSQL connector — full implementation with schema discovery.

Uses SQLAlchemy for connection management and raw SQL via
`information_schema` / `pg_catalog` for introspection.
"""

from __future__ import annotations

import time
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.connectors.base import DatabaseConnector, QueryResult
from app.connectors.normalization import normalize_rows
from app.exceptions import ConnectionError, QueryTimeoutError, SQLExecutionError
from app.logging import get_logger
from app.schema.models import (
    DatabaseSchema,
    EntitySchema,
    FieldSchema,
    FieldType,
    IndexSchema,
    RelationshipSchema,
)

logger = get_logger(__name__)

# ── Type mapping ───────────────────────────────────────────────────────────

_PG_TYPE_MAP: dict[str, FieldType] = {
    "integer": FieldType.INTEGER,
    "bigint": FieldType.INTEGER,
    "smallint": FieldType.INTEGER,
    "serial": FieldType.INTEGER,
    "bigserial": FieldType.INTEGER,
    "real": FieldType.FLOAT,
    "double precision": FieldType.FLOAT,
    "numeric": FieldType.DECIMAL,
    "decimal": FieldType.DECIMAL,
    "boolean": FieldType.BOOLEAN,
    "date": FieldType.DATE,
    "time without time zone": FieldType.TIME,
    "time with time zone": FieldType.TIME,
    "timestamp without time zone": FieldType.TIMESTAMP,
    "timestamp with time zone": FieldType.TIMESTAMP,
    "character varying": FieldType.STRING,
    "varchar": FieldType.STRING,
    "character": FieldType.STRING,
    "char": FieldType.STRING,
    "text": FieldType.TEXT,
    "bytea": FieldType.BINARY,
    "json": FieldType.JSON,
    "jsonb": FieldType.JSON,
    "uuid": FieldType.UUID,
    "ARRAY": FieldType.ARRAY,
    "USER-DEFINED": FieldType.ENUM,
}


def _normalize_pg_type(raw: str) -> FieldType:
    return _PG_TYPE_MAP.get(raw, FieldType.OTHER)


# ── Connector ──────────────────────────────────────────────────────────────


class PostgreSQLConnector(DatabaseConnector):
    """Concrete connector for PostgreSQL databases."""

    def __init__(self) -> None:
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None
        self._active_session: Session | None = None
        self._metadata: dict = {}

    # ── Lifecycle ──────────────────────────────────────────────────────

    def connect(self, connection_metadata: dict) -> None:
        """Build a SQLAlchemy engine from connection metadata.

        Expected keys: host, port, database, user, password
        Optional: sslmode
        """
        try:
            self._metadata = connection_metadata
            host = connection_metadata["host"]
            port = connection_metadata.get("port", 5432)
            database = connection_metadata["database"]
            user = connection_metadata["user"]
            password = connection_metadata["password"]
            sslmode = connection_metadata.get("sslmode", "prefer")

            url = f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{database}?sslmode={sslmode}"
            self._engine = create_engine(url, pool_pre_ping=True, pool_size=5)
            self._session_factory = sessionmaker(bind=self._engine)
            logger.info("Connected to PostgreSQL %s:%s/%s", host, port, database)
        except Exception as exc:
            raise ConnectionError(f"Failed to connect to PostgreSQL: {exc}") from exc

    def disconnect(self) -> None:
        if self._active_session:
            self._active_session.close()
            self._active_session = None
        if self._engine:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None
            logger.info("Disconnected from PostgreSQL")

    def test_connection(self) -> bool:
        if self._engine is None:
            return False
        try:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    @property
    def is_connected(self) -> bool:
        return self._engine is not None

    # ── Transaction ────────────────────────────────────────────────────

    def begin_transaction(self) -> None:
        if self._session_factory is None:
            raise ConnectionError("Not connected")
        self._active_session = self._session_factory()

    def commit(self) -> None:
        if self._active_session:
            self._active_session.commit()
            self._active_session.close()
            self._active_session = None

    def rollback(self) -> None:
        if self._active_session:
            self._active_session.rollback()
            self._active_session.close()
            self._active_session = None

    # ── Execute ────────────────────────────────────────────────────────

    def execute(
        self,
        sql: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: int | None = None,
        max_rows: int | None = None,
    ) -> QueryResult:
        if self._engine is None:
            raise ConnectionError("Not connected")

        start = time.perf_counter()
        try:
            session = self._active_session or self._session_factory()  # type: ignore[misc]
            try:
                # Set statement timeout if specified
                if timeout:
                    session.execute(text(f"SET LOCAL statement_timeout = '{timeout * 1000}'"))

                result = session.execute(text(sql), params or {})

                duration_ms = (time.perf_counter() - start) * 1000

                # SELECT-like statements return rows
                if result.returns_rows:
                    columns = list(result.keys())
                    raw_rows = [dict(row._mapping) for row in result.fetchmany(max_rows or 1000)]
                    normalized_rows = normalize_rows(raw_rows)
                    return QueryResult(
                        columns=columns,
                        rows=normalized_rows,
                        raw_rows=raw_rows,
                        row_count=len(normalized_rows),
                        duration_ms=duration_ms,
                    )
                else:
                    # INSERT / UPDATE / DELETE
                    rows_affected = result.rowcount
                    if not self._active_session:
                        session.commit()
                    return QueryResult(
                        rows_affected=rows_affected,
                        row_count=0,
                        duration_ms=duration_ms,
                    )
            finally:
                if not self._active_session:
                    session.close()

        except Exception as exc:
            duration_ms = (time.perf_counter() - start) * 1000
            err_str = str(exc)
            if "statement timeout" in err_str.lower() or "canceling statement" in err_str.lower():
                raise QueryTimeoutError(f"Query timed out after {timeout}s") from exc
            raise SQLExecutionError(f"SQL execution failed: {err_str}") from exc

    # ── Schema Discovery ───────────────────────────────────────────────

    def discover_schema(self) -> DatabaseSchema:
        """Introspect the PostgreSQL database and return a canonical schema."""
        if self._engine is None:
            raise ConnectionError("Not connected")

        logger.info("Starting schema discovery …")

        with self._engine.connect() as conn:
            # 1. Get database name
            db_name = conn.execute(text("SELECT current_database()")).scalar()

            # 2. Discover schemas (namespaces)
            namespaces = self._discover_namespaces(conn)

            # 3. Discover tables per namespace
            entities: list[EntitySchema] = []
            all_relationships: list[RelationshipSchema] = []

            for ns in namespaces:
                tables = self._discover_tables(conn, ns)
                for table_name, table_type in tables:
                    fields = self._discover_columns(conn, ns, table_name)
                    indexes = self._discover_indexes(conn, ns, table_name)
                    rels = self._discover_foreign_keys(conn, ns, table_name)

                    entity = EntitySchema(
                        name=table_name,
                        entity_type=table_type,
                        schema_name=ns,
                        fields=fields,
                        indexes=indexes,
                        relationships=rels,
                    )
                    entities.append(entity)
                    all_relationships.extend(rels)

            schema = DatabaseSchema(
                database_name=db_name or "",
                database_type="postgresql",
                namespaces=namespaces,
                entities=entities,
                relationships=all_relationships,
            )
            logger.info(
                "Discovery complete: %d namespaces, %d entities, %d relationships",
                len(namespaces),
                len(entities),
                len(all_relationships),
            )
            return schema

    # ── Private Discovery Helpers ──────────────────────────────────────

    @staticmethod
    def _discover_namespaces(conn) -> list[str]:
        result = conn.execute(
            text(
                """
                SELECT schema_name
                FROM information_schema.schemata
                WHERE schema_name NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
                ORDER BY schema_name
                """
            )
        )
        return [row[0] for row in result]

    @staticmethod
    def _discover_tables(conn, schema: str) -> list[tuple[str, str]]:
        result = conn.execute(
            text(
                """
                SELECT table_name,
                       CASE table_type
                           WHEN 'BASE TABLE' THEN 'table'
                           WHEN 'VIEW' THEN 'view'
                           ELSE 'table'
                       END AS entity_type
                FROM information_schema.tables
                WHERE table_schema = :schema
                  AND table_type IN ('BASE TABLE', 'VIEW')
                ORDER BY table_name
                """
            ),
            {"schema": schema},
        )
        return [(row[0], row[1]) for row in result]

    @staticmethod
    def _discover_columns(conn, schema: str, table: str) -> list[FieldSchema]:
        result = conn.execute(
            text(
                """
                SELECT
                    c.column_name,
                    c.data_type,
                    c.udt_name,
                    c.is_nullable,
                    c.column_default,
                    c.character_maximum_length,
                    CASE WHEN pk.column_name IS NOT NULL THEN true ELSE false END AS is_pk,
                    CASE WHEN uq.column_name IS NOT NULL THEN true ELSE false END AS is_unique
                FROM information_schema.columns c
                LEFT JOIN (
                    SELECT kcu.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                        ON tc.constraint_name = kcu.constraint_name
                        AND tc.table_schema = kcu.table_schema
                    WHERE tc.table_schema = :schema
                      AND tc.table_name = :table
                      AND tc.constraint_type = 'PRIMARY KEY'
                ) pk ON pk.column_name = c.column_name
                LEFT JOIN (
                    SELECT kcu.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                        ON tc.constraint_name = kcu.constraint_name
                        AND tc.table_schema = kcu.table_schema
                    WHERE tc.table_schema = :schema
                      AND tc.table_name = :table
                      AND tc.constraint_type = 'UNIQUE'
                ) uq ON uq.column_name = c.column_name
                WHERE c.table_schema = :schema AND c.table_name = :table
                ORDER BY c.ordinal_position
                """
            ),
            {"schema": schema, "table": table},
        )
        fields: list[FieldSchema] = []
        for row in result:
            native = row[1]
            if row[5]:  # character_maximum_length
                native = f"{native}({row[5]})"
            fields.append(
                FieldSchema(
                    name=row[0],
                    native_type=native,
                    normalized_type=_normalize_pg_type(row[1]),
                    nullable=row[3] == "YES",
                    default=row[4],
                    primary_key=bool(row[6]),
                    unique=bool(row[7]),
                )
            )
        return fields

    @staticmethod
    def _discover_indexes(conn, schema: str, table: str) -> list[IndexSchema]:
        result = conn.execute(
            text(
                """
                SELECT
                    i.relname AS index_name,
                    array_agg(a.attname ORDER BY x.n) AS columns,
                    ix.indisunique AS is_unique
                FROM pg_catalog.pg_index ix
                JOIN pg_catalog.pg_class t ON t.oid = ix.indrelid
                JOIN pg_catalog.pg_class i ON i.oid = ix.indexrelid
                JOIN pg_catalog.pg_namespace n ON n.oid = t.relnamespace
                CROSS JOIN LATERAL unnest(ix.indkey) WITH ORDINALITY AS x(attnum, n)
                JOIN pg_catalog.pg_attribute a
                    ON a.attrelid = t.oid AND a.attnum = x.attnum
                WHERE n.nspname = :schema
                  AND t.relname = :table
                  AND NOT ix.indisprimary
                GROUP BY i.relname, ix.indisunique
                ORDER BY i.relname
                """
            ),
            {"schema": schema, "table": table},
        )
        return [
            IndexSchema(name=row[0], columns=list(row[1]), unique=bool(row[2]))
            for row in result
        ]

    @staticmethod
    def _discover_foreign_keys(conn, schema: str, table: str) -> list[RelationshipSchema]:
        result = conn.execute(
            text(
                """
                SELECT
                    tc.constraint_name,
                    kcu.column_name,
                    ccu.table_name  AS ref_table,
                    ccu.column_name AS ref_column
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                    ON tc.constraint_name = kcu.constraint_name
                    AND tc.table_schema = kcu.table_schema
                JOIN information_schema.constraint_column_usage ccu
                    ON ccu.constraint_name = tc.constraint_name
                    AND ccu.table_schema = tc.table_schema
                WHERE tc.constraint_type = 'FOREIGN KEY'
                  AND tc.table_schema = :schema
                  AND tc.table_name = :table
                ORDER BY tc.constraint_name
                """
            ),
            {"schema": schema, "table": table},
        )
        return [
            RelationshipSchema(
                name=row[0],
                from_entity=table,
                from_field=row[1],
                to_entity=row[2],
                to_field=row[3],
            )
            for row in result
        ]
