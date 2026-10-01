"""Schema → Text formatter.

Converts a canonical DatabaseSchema into an optimised text representation
that goes into the LLM context window.
"""

from __future__ import annotations

from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema


def format_schema_for_llm(
    schema: DatabaseSchema,
    business_context: dict[str, Any] | None = None,
) -> str:
    """Render the schema along with organizational business understanding for LLM context."""
    lines: list[str] = []

    if business_context:
        lines.append("=== BUSINESS CONTEXT & ORGANIZATIONAL DOMAIN ===")
        if business_context.get("domain"):
            lines.append(f"BUSINESS DOMAIN: {business_context['domain']}")
        if business_context.get("summary"):
            lines.append(f"ORGANIZATIONAL CONTEXT: {business_context['summary']}")

        entities = business_context.get("entities", [])
        if entities:
            lines.append("BUSINESS CONCEPTS & ENTITIES:")
            for ent in entities:
                term = ent.get("business_term") or ent.get("name")
                desc = ent.get("description", "")
                tbl = ent.get("table_name") or ent.get("name")
                lines.append(f"  • {tbl} → {term} ({desc})")

        processes = business_context.get("processes", [])
        if processes:
            lines.append("CORE BUSINESS PROCESSES:")
            for p in processes:
                lines.append(f"  • {p}")

        kpis = business_context.get("kpis", [])
        if kpis:
            lines.append("KEY METRICS & PERFORMANCE INDICATORS:")
            for k in kpis:
                lines.append(f"  • {k}")

        lines.append("================================================")
        lines.append("")

    if schema.database_name:
        lines.append(f"DATABASE: {schema.database_name}")
    if schema.database_type:
        lines.append(f"TYPE: {schema.database_type}")
    if schema.description:
        lines.append(f"DESCRIPTION: {schema.description}")
    lines.append("")

    for entity in schema.entities:
        lines.extend(_format_entity(entity))
        lines.append("")

    # Global relationships summary (if any exist beyond per-entity ones)
    if schema.relationships:
        lines.append("RELATIONSHIPS:")
        for rel in schema.relationships:
            lines.append(f"  {rel.from_entity}.{rel.from_field} → {rel.to_entity}.{rel.to_field}")
        lines.append("")

    return "\n".join(lines).strip()


def _format_entity(entity: EntitySchema) -> list[str]:
    """Format a single entity (table/view)."""
    header = f"TABLE: {entity.name}"
    if entity.schema_name and entity.schema_name != "public":
        header = f"TABLE: {entity.schema_name}.{entity.name}"
    if entity.entity_type == "view":
        header = header.replace("TABLE:", "VIEW:")

    lines = [header]
    if entity.description:
        lines.append(f"DESCRIPTION: {entity.description}")

    lines.append("COLUMNS:")
    for field in entity.fields:
        lines.extend(_format_field(field))

    if entity.indexes:
        lines.append("INDEXES:")
        for idx in entity.indexes:
            unique_tag = " (UNIQUE)" if idx.unique else ""
            lines.append(f"  {idx.name}: [{', '.join(idx.columns)}]{unique_tag}")

    if entity.relationships:
        lines.append("FOREIGN KEYS:")
        for rel in entity.relationships:
            lines.append(f"  {rel.from_field} → {rel.to_entity}.{rel.to_field}")

    return lines


def _format_field(field: FieldSchema) -> list[str]:
    """Format a single field (column)."""
    parts = [f"  {field.name}"]
    parts.append(f"    TYPE: {field.native_type or field.normalized_type.value}")
    if field.primary_key:
        parts.append("    PRIMARY KEY: yes")
    if field.unique and not field.primary_key:
        parts.append("    UNIQUE: yes")
    if not field.nullable:
        parts.append("    NOT NULL: yes")
    if field.default:
        parts.append(f"    DEFAULT: {field.default}")
    if field.description:
        parts.append(f"    DESCRIPTION: {field.description}")
    if field.allowed_values:
        parts.append(f"    ALLOWED VALUES: {', '.join(field.allowed_values)}")
    return parts
