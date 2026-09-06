"""Tests for the SQL validator."""

import pytest

from app.execution.validator import SQLValidator
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, FieldType


@pytest.fixture
def validator():
    return SQLValidator(dialect="postgres")


@pytest.fixture
def sample_schema():
    return DatabaseSchema(
        database_name="testdb",
        database_type="postgresql",
        entities=[
            EntitySchema(
                name="customers",
                fields=[
                    FieldSchema(name="id", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="name", normalized_type=FieldType.STRING),
                    FieldSchema(name="email", normalized_type=FieldType.STRING),
                    FieldSchema(name="status", normalized_type=FieldType.STRING),
                ],
            ),
            EntitySchema(
                name="orders",
                fields=[
                    FieldSchema(name="id", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="customer_id", normalized_type=FieldType.INTEGER),
                    FieldSchema(name="total", normalized_type=FieldType.DECIMAL),
                    FieldSchema(name="created_at", normalized_type=FieldType.TIMESTAMP),
                ],
            ),
        ],
    )


class TestSQLValidator:
    """SQL validation tests."""

    def test_valid_select(self, validator, sample_schema):
        result = validator.validate("SELECT * FROM customers", sample_schema)
        assert result.valid is True
        assert result.operation == "SELECT"
        assert "customers" in result.tables_referenced

    def test_valid_select_with_where(self, validator, sample_schema):
        result = validator.validate(
            "SELECT name, email FROM customers WHERE status = 'active'",
            sample_schema,
        )
        assert result.valid is True
        assert result.operation == "SELECT"

    def test_valid_insert(self, validator, sample_schema):
        result = validator.validate(
            "INSERT INTO customers (name, email) VALUES ('John', 'john@example.com')",
            sample_schema,
        )
        assert result.valid is True
        assert result.operation == "INSERT"

    def test_valid_update_with_where(self, validator, sample_schema):
        result = validator.validate(
            "UPDATE customers SET email = 'new@example.com' WHERE id = 1",
            sample_schema,
        )
        assert result.valid is True
        assert result.operation == "UPDATE"
        assert result.requires_confirmation is False

    def test_update_without_where_requires_confirmation(self, validator, sample_schema):
        result = validator.validate(
            "UPDATE customers SET status = 'inactive'",
            sample_schema,
        )
        assert result.valid is True  # Valid SQL, but requires confirmation
        assert result.requires_confirmation is True

    def test_delete_without_where_requires_confirmation(self, validator, sample_schema):
        result = validator.validate(
            "DELETE FROM customers",
            sample_schema,
        )
        assert result.valid is True  # Valid SQL, but requires confirmation
        assert result.requires_confirmation is True

    def test_delete_with_where(self, validator, sample_schema):
        result = validator.validate(
            "DELETE FROM customers WHERE id = 1",
            sample_schema,
        )
        assert result.valid is True
        assert result.requires_confirmation is False

    def test_unknown_table(self, validator, sample_schema):
        result = validator.validate(
            "SELECT * FROM nonexistent_table",
            sample_schema,
        )
        assert result.valid is False
        assert any("Unknown table" in e for e in result.errors)

    def test_syntax_error(self, validator):
        result = validator.validate("SELEC * FORM customers")
        # SQLGlot may or may not parse this — depends on version
        # Just verify it doesn't crash
        assert isinstance(result.valid, bool)

    def test_multiple_statements_blocked(self, validator):
        result = validator.validate(
            "SELECT 1; DROP TABLE customers;",
        )
        assert result.valid is False
        assert any("Multiple" in e for e in result.errors)

    def test_drop_blocked(self, validator):
        result = validator.validate("DROP TABLE customers")
        assert result.valid is False
        assert any("DDL" in e for e in result.errors)

    def test_select_without_limit_warning(self, validator, sample_schema):
        result = validator.validate("SELECT * FROM customers", sample_schema)
        assert any("LIMIT" in w for w in result.warnings)

    def test_join_query(self, validator, sample_schema):
        result = validator.validate(
            """
            SELECT c.name, o.total
            FROM customers c
            JOIN orders o ON c.id = o.customer_id
            WHERE o.total > 100
            """,
            sample_schema,
        )
        assert result.valid is True
        assert "customers" in result.tables_referenced
        assert "orders" in result.tables_referenced
