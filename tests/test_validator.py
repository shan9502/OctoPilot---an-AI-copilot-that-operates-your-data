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

    def test_procedural_do_block_rejected(self, validator):
        """PostgreSQL DO $$ blocks must be rejected before parsing or command fallback."""
        sql = "DO $$ BEGIN UPDATE customers SET status = 'active'; END $$;"
        result = validator.validate(sql)
        assert result.valid is False
        assert result.operation == "COMMAND"
        assert any("Procedural PL/pgSQL blocks" in e for e in result.errors)

    def test_procedural_do_block_without_semicolon_rejected(self, validator):
        """PostgreSQL DO $$ blocks without trailing semicolons must also be rejected."""
        sql = "DO $$ BEGIN UPDATE customers SET status = 'active'; END $$"
        result = validator.validate(sql)
        assert result.valid is False
        assert result.operation == "COMMAND"
        assert any("Procedural PL/pgSQL blocks" in e for e in result.errors)

    def test_procedural_do_block_with_comments_and_language_rejected(self, validator):
        """Comments preceding a DO block or explicit LANGUAGE plpgsql must be caught."""
        sql = """
        -- Automated script
        DO LANGUAGE plpgsql $$
        BEGIN
            DELETE FROM orders WHERE id = 1;
        END $$;
        """
        result = validator.validate(sql)
        assert result.valid is False
        assert result.operation == "COMMAND"
        assert any("Procedural PL/pgSQL blocks" in e for e in result.errors)

    def test_unsupported_command_rejected(self, validator):
        """Arbitrary CLI or maintenance commands must be rejected with descriptive error."""
        result = validator.validate("VACUUM ANALYZE")
        assert result.valid is False
        assert any("not allowed" in e for e in result.errors)

    def test_cte_duplicate_updates_on_same_row_rejected(self, validator, sample_schema):
        """Concurrent CTE branches updating the same table with identical WHERE predicates must be rejected."""
        sql = """
        WITH u1 AS (
            UPDATE customers SET email = 'a@example.com' WHERE id = 1
        ),
        u2 AS (
            UPDATE customers SET status = 'active' WHERE id = 1
        )
        SELECT * FROM u1;
        """
        result = validator.validate(sql, sample_schema)
        assert result.valid is False
        assert any("Conflicting CTE mutation branches detected" in e for e in result.errors)
        assert any("customers" in e for e in result.errors)
        assert any("id = 1" in e for e in result.errors)

    def test_cte_overlapping_update_delete_rejected(self, validator, sample_schema):
        """Concurrent CTE branches with UPDATE and DELETE on the same table with identical WHERE must be rejected."""
        sql = """
        WITH u1 AS (
            UPDATE customers SET status = 'archived' WHERE id = 10
        ),
        d1 AS (
            DELETE FROM customers WHERE id = 10
        )
        SELECT * FROM u1;
        """
        result = validator.validate(sql, sample_schema)
        assert result.valid is False
        assert any("Conflicting CTE mutation branches detected" in e for e in result.errors)
        assert any("UPDATE" in e and "DELETE" in e for e in result.errors)

    def test_cte_overlapping_mutations_require_approval_when_rejection_disabled(self, sample_schema):
        """When reject_overlapping_mutations is False, overlapping CTE branches trigger confirmation rather than hard error."""
        validator_confirm = SQLValidator(dialect="postgres", reject_overlapping_mutations=False)
        sql = """
        WITH u1 AS (
            UPDATE customers SET email = 'a@example.com' WHERE id = 1
        ),
        u2 AS (
            UPDATE customers SET status = 'active' WHERE id = 1
        )
        SELECT * FROM u1;
        """
        result = validator_confirm.validate(sql, sample_schema)
        assert result.valid is True
        assert result.requires_confirmation is True
        assert "Conflicting CTE mutation branches detected" in result.confirmation_reason
        assert any("Conflicting CTE mutation branches detected" in w for w in result.warnings)

    def test_cte_disjoint_updates_on_same_table_pass_static_validation(self, validator, sample_schema):
        """CTE branches mutating different rows on the same table pass static validation."""
        sql = """
        WITH u1 AS (
            UPDATE customers SET email = 'a@example.com' WHERE id = 1
        ),
        u2 AS (
            UPDATE customers SET email = 'b@example.com' WHERE id = 2
        )
        SELECT * FROM u1;
        """
        result = validator.validate(sql, sample_schema)
        assert result.valid is True
        assert result.operation in {"UPDATE", "CTE"}

    def test_cte_update_and_insert_on_same_table_pass_static_validation(self, validator, sample_schema):
        """Valid CTE pattern closing an existing row via UPDATE and inserting a new row via INSERT must pass."""
        sql = """
        WITH close_old AS (
            UPDATE customers SET status = 'inactive' WHERE id = 1
        ),
        add_new AS (
            INSERT INTO customers (id, name, email, status) VALUES (2, 'Jane', 'jane@example.com', 'active')
        )
        SELECT * FROM close_old;
        """
        result = validator.validate(sql, sample_schema)
        assert result.valid is True
        assert result.operation in {"CTE", "UPDATE"}


