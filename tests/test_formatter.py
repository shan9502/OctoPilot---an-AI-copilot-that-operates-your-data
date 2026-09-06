"""Tests for the schema formatter."""

import pytest

from app.schema.formatter import format_schema_for_llm
from app.schema.models import (
    DatabaseSchema,
    EntitySchema,
    FieldSchema,
    FieldType,
    IndexSchema,
    RelationshipSchema,
)


@pytest.fixture
def ecommerce_schema():
    return DatabaseSchema(
        database_name="ecommerce",
        database_type="postgresql",
        entities=[
            EntitySchema(
                name="customers",
                description="Customer accounts",
                fields=[
                    FieldSchema(
                        name="id",
                        native_type="integer",
                        normalized_type=FieldType.INTEGER,
                        primary_key=True,
                        nullable=False,
                        description="Unique customer identifier",
                    ),
                    FieldSchema(
                        name="email",
                        native_type="varchar(255)",
                        normalized_type=FieldType.STRING,
                        unique=True,
                        nullable=False,
                        description="Customer email address",
                    ),
                    FieldSchema(
                        name="status",
                        native_type="varchar(20)",
                        normalized_type=FieldType.STRING,
                        description="Account status",
                        allowed_values=["active", "inactive", "suspended"],
                    ),
                ],
            ),
            EntitySchema(
                name="orders",
                description="Customer orders",
                fields=[
                    FieldSchema(
                        name="id",
                        native_type="integer",
                        normalized_type=FieldType.INTEGER,
                        primary_key=True,
                        nullable=False,
                    ),
                    FieldSchema(
                        name="customer_id",
                        native_type="integer",
                        normalized_type=FieldType.INTEGER,
                        nullable=False,
                    ),
                ],
                relationships=[
                    RelationshipSchema(
                        from_entity="orders",
                        from_field="customer_id",
                        to_entity="customers",
                        to_field="id",
                    )
                ],
            ),
        ],
    )


class TestSchemaFormatter:
    def test_includes_database_info(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "DATABASE: ecommerce" in text
        assert "TYPE: postgresql" in text

    def test_includes_tables(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "TABLE: customers" in text
        assert "TABLE: orders" in text

    def test_includes_descriptions(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "Customer accounts" in text
        assert "Unique customer identifier" in text

    def test_includes_primary_keys(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "PRIMARY KEY: yes" in text

    def test_includes_allowed_values(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "ALLOWED VALUES:" in text
        assert "active" in text

    def test_includes_foreign_keys(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert "FOREIGN KEYS:" in text
        assert "customer_id" in text

    def test_output_is_not_empty(self, ecommerce_schema):
        text = format_schema_for_llm(ecommerce_schema)
        assert len(text) > 100
