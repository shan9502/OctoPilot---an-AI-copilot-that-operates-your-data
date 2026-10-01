"""Schema retrieval — selects the relevant portions of a schema for a given query.

For the MVP, this returns the full schema.  Later it will filter based on
entity names / keyword matching / embeddings.
"""

from __future__ import annotations

from app.schema.formatter import format_schema_for_llm
from app.schema.models import DatabaseSchema


class SchemaRetriever:
    """Retrieve and format schema context for the LLM."""

    def retrieve(
        self,
        schema: DatabaseSchema,
        user_request: str,
        business_context: dict[str, Any] | None = None,
    ) -> str:
        """Return formatted schema text relevant to the user's request.

        Includes high-level business understanding and organizational context alongside
        the database schema entities.
        """
        return format_schema_for_llm(schema, business_context=business_context)
