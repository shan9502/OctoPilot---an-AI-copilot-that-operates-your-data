"""Tests for the canonical schema models."""

import pytest

from app.schema.models import (
    DatabaseSchema,
    EntitySchema,
    FieldSchema,
    FieldType,
    RelationshipSchema,
)


class TestCanonicalSchema:
    def test_field_schema_defaults(self):
        field = FieldSchema(name="id")
        assert field.nullable is True
        assert field.primary_key is False
        assert field.normalized_type == FieldType.OTHER

    def test_entity_schema(self):
        entity = EntitySchema(
            name="customers",
            fields=[
                FieldSchema(name="id", primary_key=True, normalized_type=FieldType.INTEGER),
                FieldSchema(name="email", normalized_type=FieldType.STRING),
            ],
        )
        assert len(entity.fields) == 2
        assert entity.entity_type == "table"

    def test_database_schema_serialization(self):
        schema = DatabaseSchema(
            database_name="test",
            database_type="postgresql",
            entities=[
                EntitySchema(
                    name="users",
                    fields=[FieldSchema(name="id")],
                )
            ],
        )
        data = schema.model_dump()
        assert data["database_name"] == "test"
        assert len(data["entities"]) == 1

        # Round-trip
        restored = DatabaseSchema.model_validate(data)
        assert restored.database_name == "test"

    def test_relationship_schema(self):
        rel = RelationshipSchema(
            from_entity="orders",
            from_field="customer_id",
            to_entity="customers",
            to_field="id",
        )
        assert rel.relationship_type == "many_to_one"
