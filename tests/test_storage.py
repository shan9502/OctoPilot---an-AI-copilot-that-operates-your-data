"""Tests for the storage repositories."""

import pytest
from app.storage.models import init_db
from app.storage.repositories import ConnectionRepository, SchemaRepository, ExecutionRepository
from app.exceptions import ConnectionNotFoundError, SchemaNotFoundError


@pytest.fixture
def session_factory(tmp_path):
    db_path = str(tmp_path / "test.db")
    return init_db(db_path)


@pytest.fixture
def connection_repo(session_factory):
    return ConnectionRepository(session_factory)


@pytest.fixture
def schema_repo(session_factory):
    return SchemaRepository(session_factory)


@pytest.fixture
def execution_repo(session_factory):
    return ExecutionRepository(session_factory)


class TestConnectionRepository:
    def test_create_and_get(self, connection_repo):
        conn = connection_repo.create(
            name="Test DB",
            database_type="postgresql",
            connection_metadata={"host": "localhost", "port": 5432},
        )
        assert conn.id is not None
        assert conn.name == "Test DB"
        assert conn.status == "pending"

        retrieved = connection_repo.get(conn.id)
        assert retrieved.name == "Test DB"

    def test_get_not_found(self, connection_repo):
        with pytest.raises(ConnectionNotFoundError):
            connection_repo.get("nonexistent")

    def test_list_all(self, connection_repo):
        connection_repo.create(name="DB1", database_type="postgresql", connection_metadata={})
        connection_repo.create(name="DB2", database_type="mysql", connection_metadata={})
        all_conns = connection_repo.list_all()
        assert len(all_conns) == 2

    def test_update_status(self, connection_repo):
        conn = connection_repo.create(name="DB", database_type="postgresql", connection_metadata={})
        updated = connection_repo.update_status(conn.id, "active")
        assert updated.status == "active"

    def test_delete(self, connection_repo):
        conn = connection_repo.create(name="DB", database_type="postgresql", connection_metadata={})
        connection_repo.delete(conn.id)
        with pytest.raises(ConnectionNotFoundError):
            connection_repo.get(conn.id)


class TestSchemaRepository:
    def test_save_and_get_latest(self, schema_repo, connection_repo):
        conn = connection_repo.create(name="DB", database_type="postgresql", connection_metadata={})

        s1 = schema_repo.save(connection_id=conn.id, schema_json={"version": 1})
        assert s1.version == 1

        s2 = schema_repo.save(connection_id=conn.id, schema_json={"version": 2})
        assert s2.version == 2

        latest = schema_repo.get_latest(conn.id)
        assert latest.version == 2

    def test_get_latest_not_found(self, schema_repo):
        with pytest.raises(SchemaNotFoundError):
            schema_repo.get_latest("nonexistent")


class TestExecutionRepository:
    def test_create_and_complete(self, execution_repo, connection_repo):
        conn = connection_repo.create(name="DB", database_type="postgresql", connection_metadata={})

        ex = execution_repo.create(
            connection_id=conn.id,
            user_request="Show customers",
            generated_sql="SELECT * FROM customers",
        )
        assert ex.status == "pending"

        completed = execution_repo.complete(
            ex.id,
            status="success",
            rows_affected=5,
            result_json=[{"id": 1}],
            duration_ms=42.5,
        )
        assert completed.status == "success"
        assert completed.rows_affected == 5
