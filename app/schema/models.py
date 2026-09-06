"""Canonical schema Pydantic models.

These are database-agnostic: SQL tables → entities, columns → fields.
The same structure will eventually hold NoSQL collections.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class FieldType(str, Enum):
    """Normalised field type across database engines."""

    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    DECIMAL = "decimal"
    BOOLEAN = "boolean"
    DATE = "date"
    DATETIME = "datetime"
    TIME = "time"
    TIMESTAMP = "timestamp"
    TEXT = "text"
    BINARY = "binary"
    JSON = "json"
    UUID = "uuid"
    ARRAY = "array"
    ENUM = "enum"
    OTHER = "other"


class FieldSchema(BaseModel):
    """A single field (column) within an entity (table)."""

    name: str
    native_type: str = Field(default="", description="Raw type as reported by the database")
    normalized_type: FieldType = FieldType.OTHER
    nullable: bool = True
    primary_key: bool = False
    unique: bool = False
    default: str | None = None
    description: str = ""
    allowed_values: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class IndexSchema(BaseModel):
    """An index on an entity."""

    name: str
    columns: list[str]
    unique: bool = False


class RelationshipSchema(BaseModel):
    """A foreign-key relationship between two entities."""

    name: str = ""
    from_entity: str
    from_field: str
    to_entity: str
    to_field: str
    relationship_type: str = "many_to_one"  # many_to_one | one_to_one | one_to_many


class EntitySchema(BaseModel):
    """An entity (table / collection)."""

    name: str
    entity_type: str = "table"  # table | view | collection
    schema_name: str = "public"
    description: str = ""
    fields: list[FieldSchema] = Field(default_factory=list)
    indexes: list[IndexSchema] = Field(default_factory=list)
    relationships: list[RelationshipSchema] = Field(default_factory=list)


class DatabaseSchema(BaseModel):
    """Top-level canonical schema for an entire database."""

    database_name: str = ""
    database_type: str = ""  # postgresql | mysql | ...
    description: str = ""
    namespaces: list[str] = Field(default_factory=list, description="Schemas / databases discovered")
    entities: list[EntitySchema] = Field(default_factory=list)
    relationships: list[RelationshipSchema] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
