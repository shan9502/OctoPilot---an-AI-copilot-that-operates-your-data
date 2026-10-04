"""Tests for business goal understanding, domain semantics, and context-aware quick prompts."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.knowledge.business_semantics import analyze_business_semantics
from app.knowledge.service import DatabaseKnowledgeService
from app.knowledge.sync import DatabaseSyncService
from app.schema.formatter import format_schema_for_llm
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, RelationshipSchema
from app.storage.models import init_db
from app.storage.repositories import (
    ConnectionRepository,
    DatabaseKnowledgeRepository,
    SchemaRepository,
)


def _hr_schema() -> DatabaseSchema:
    return DatabaseSchema(
        database_name="employees_db",
        database_type="postgresql",
        entities=[
            EntitySchema(
                name="department",
                fields=[
                    FieldSchema(name="id", primary_key=True),
                    FieldSchema(name="dept_name"),
                ],
            ),
            EntitySchema(
                name="employees",
                fields=[
                    FieldSchema(name="emp_no", primary_key=True),
                    FieldSchema(name="birth_date"),
                    FieldSchema(name="first_name"),
                    FieldSchema(name="last_name"),
                    FieldSchema(name="hire_date"),
                ],
            ),
            EntitySchema(
                name="dept_emp",
                fields=[
                    FieldSchema(name="emp_no", primary_key=True),
                    FieldSchema(name="dept_no", primary_key=True),
                    FieldSchema(name="from_date"),
                    FieldSchema(name="to_date"),
                ],
            ),
            EntitySchema(
                name="salaries",
                fields=[
                    FieldSchema(name="emp_no", primary_key=True),
                    FieldSchema(name="salary"),
                    FieldSchema(name="from_date"),
                    FieldSchema(name="to_date"),
                ],
            ),
        ],
    )


def _ecommerce_schema() -> DatabaseSchema:
    return DatabaseSchema(
        database_name="store_db",
        database_type="postgresql",
        entities=[
            EntitySchema(
                name="customers",
                fields=[
                    FieldSchema(name="id", primary_key=True),
                    FieldSchema(name="name"),
                    FieldSchema(name="email"),
                ],
            ),
            EntitySchema(
                name="orders",
                fields=[
                    FieldSchema(name="id", primary_key=True),
                    FieldSchema(name="customer_id"),
                    FieldSchema(name="total_amount"),
                    FieldSchema(name="order_date"),
                ],
            ),
            EntitySchema(
                name="products",
                fields=[
                    FieldSchema(name="id", primary_key=True),
                    FieldSchema(name="name"),
                    FieldSchema(name="price"),
                ],
            ),
        ],
    )


def test_business_semantics_detects_hr_domain():
    schema = _hr_schema()
    ctx = analyze_business_semantics(schema)

    assert ctx.domain_key == "workforce"
    assert "Human Resources" in ctx.domain
    assert len(ctx.entities) == 4
    assert len(ctx.processes) > 0
    assert len(ctx.kpis) > 0

    # Verify context-aware business quick prompts
    assert any("growing the fastest" in p for p in ctx.quick_prompts)
    assert any("overview of the organization" in p.lower() or "overview of the business" in p.lower() for p in ctx.quick_prompts)

    # CRITICAL: Verify NO technical prompts exist
    for p in ctx.quick_prompts:
        p_lower = p.lower()
        assert "show all tables" not in p_lower
        assert "show database version" not in p_lower
        assert "count rows" not in p_lower
        assert "show schema" not in p_lower


def test_business_semantics_detects_ecommerce_domain():
    schema = _ecommerce_schema()
    ctx = analyze_business_semantics(schema)

    assert ctx.domain_key == "ecommerce"
    assert "Commercial" in ctx.domain or "E-Commerce" in ctx.domain
    assert any("highest-value customers" in p.lower() for p in ctx.quick_prompts)
    assert any("underperforming" in p.lower() for p in ctx.quick_prompts)
    assert any("purchased recently" in p.lower() for p in ctx.quick_prompts)

    # CRITICAL: Verify NO technical prompts exist
    for p in ctx.quick_prompts:
        p_lower = p.lower()
        assert "show all tables" not in p_lower
        assert "show database version" not in p_lower
        assert "count rows" not in p_lower
        assert "show schema" not in p_lower


def test_schema_formatter_includes_business_context():
    schema = _hr_schema()
    ctx = analyze_business_semantics(schema)
    formatted = format_schema_for_llm(schema, business_context=ctx.to_dict())

    assert "=== BUSINESS CONTEXT & ORGANIZATIONAL DOMAIN ===" in formatted
    assert "BUSINESS DOMAIN: Human Resources & Workforce Management" in formatted
    assert "CORE BUSINESS PROCESSES:" in formatted
    assert "KEY METRICS & PERFORMANCE INDICATORS:" in formatted
    assert "TABLE: department" in formatted


def test_database_knowledge_service_provides_business_context(tmp_path):
    sf = init_db(str(tmp_path / "agent.db"))
    connections = ConnectionRepository(sf)
    schemas = SchemaRepository(sf)
    knowledge_repo = DatabaseKnowledgeRepository(sf)

    connection = connections.create(name="Acme Corp", database_type="postgresql", connection_metadata={})
    schema = _hr_schema()
    schemas.save(connection_id=connection.id, schema_json=schema.model_dump())

    service = DatabaseKnowledgeService(knowledge_repo, schemas)
    ctx = service.get_business_context(connection.id)

    assert ctx["domain_key"] == "workforce"
    assert len(ctx["quick_prompts"]) > 0

    prompts = service.get_quick_prompts(connection.id)
    assert len(prompts) > 0
    assert any("growing the fastest" in p for p in prompts)


def test_api_business_context_and_quick_prompts(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.routes.connections import create_connection_routes
    from app.config import Settings
    from app.services import create_services

    settings = Settings(sqlite_db_path=str(tmp_path / "test.db"), api_debug=True)
    services = create_services(settings)
    app = FastAPI()
    app.include_router(create_connection_routes(services))

    client = TestClient(app)

    # Create connection
    resp = client.post("/connections", json={
        "name": "Acme Global",
        "database_type": "postgresql",
        "host": "localhost",
        "port": 5432,
        "database": "acme",
        "user": "postgres",
        "password": "secretpassword",
    })
    assert resp.status_code == 201
    conn_id = resp.json()["id"]

    # Save schema
    schema = _hr_schema()
    services.schema_repo.save(connection_id=conn_id, schema_json=schema.model_dump())

    # Test GET /connections/{id}/business-context
    bc_resp = client.get(f"/connections/{conn_id}/business-context")
    assert bc_resp.status_code == 200
    bc_data = bc_resp.json()
    assert bc_data["domain_key"] == "workforce"
    assert "Human Resources" in bc_data["domain"]
    assert len(bc_data["entities"]) == 4
    assert len(bc_data["quick_prompts"]) > 0

    # Test GET /connections/{id}/quick-prompts
    qp_resp = client.get(f"/connections/{conn_id}/quick-prompts")
    assert qp_resp.status_code == 200
    qp_data = qp_resp.json()
    assert len(qp_data["prompts"]) > 0
    assert any("growing the fastest" in p for p in qp_data["prompts"])
