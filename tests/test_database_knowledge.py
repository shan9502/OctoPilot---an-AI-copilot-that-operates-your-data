"""Tests for the local database-intelligence store and retrieval API."""

from __future__ import annotations

from app.knowledge.service import DatabaseKnowledgeService
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, RelationshipSchema
from app.storage.models import init_db
from app.storage.repositories import (
    ConnectionRepository,
    DatabaseKnowledgeRepository,
    SchemaRepository,
)


def _schema() -> DatabaseSchema:
    return DatabaseSchema(
        database_name="shop",
        database_type="postgresql",
        entities=[
            EntitySchema(
                name="customers",
                fields=[FieldSchema(name="id", primary_key=True), FieldSchema(name="email")],
            ),
            EntitySchema(
                name="orders",
                fields=[FieldSchema(name="id", primary_key=True), FieldSchema(name="customer_id")],
                relationships=[
                    RelationshipSchema(
                        from_entity="orders", from_field="customer_id", to_entity="customers", to_field="id"
                    )
                ],
            ),
        ],
    )


def test_authoritative_graph_and_search_are_published(tmp_path):
    sf = init_db(str(tmp_path / "agent.db"))
    connections = ConnectionRepository(sf)
    schemas = SchemaRepository(sf)
    knowledge_repo = DatabaseKnowledgeRepository(sf)
    connection = connections.create(name="Shop", database_type="postgresql", connection_metadata={})
    schema = _schema()
    snapshot = schemas.save(connection_id=connection.id, schema_json=schema.model_dump())
    knowledge_repo.upsert_profile(connection.id, {
        "database_name": "shop", "database_type": "postgresql", "capabilities": ["select"],
        "features": {}, "schema_fingerprint": "abc",
    })
    knowledge_repo.replace_authoritative_graph(connection.id, snapshot.version, schema.model_dump())

    service = DatabaseKnowledgeService(knowledge_repo, schemas)
    assert service.get_table(connection.id, "customers")["name"] == "customers"
    assert service.search_tables(connection.id, "customer email")[0]["name"] == "customers"
    assert service.get_related_tables(connection.id, "orders") == ["customers"]
    assert service.get_database_capabilities(connection.id) == ["select"]
    assert "TABLE: customers" in service.get_relevant_schema(connection.id, "show customer email")


def test_inferences_remain_separate_from_authoritative_graph(tmp_path):
    sf = init_db(str(tmp_path / "agent.db"))
    connections = ConnectionRepository(sf)
    repo = DatabaseKnowledgeRepository(sf)
    connection = connections.create(name="Shop", database_type="postgresql", connection_metadata={})
    inference = repo.add_inference(
        connection.id,
        subject_type="entity",
        subject_name="public.customers",
        inference_type="likely_domain_concept",
        value="customer",
        confidence=0.45,
    )
    assert inference.value == "customer"
    assert repo.list_entities(connection.id) == []
