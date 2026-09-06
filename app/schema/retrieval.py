"""Schema retrieval — selects the relevant portions of a schema for a given query.

For the MVP, this returns the full schema.  Later it will filter based on
entity names / keyword matching / embeddings.
"""

from __future__ import annotations

from app.schema.models import DatabaseSchema
from app.schema.formatter import format_schema_for_llm


class SchemaRetriever:
    """Retrieve and format schema context for the LLM."""

    def retrieve(self, schema: DatabaseSchema, user_request: str) -> str:
        """Return formatted schema text relevant to the user's request.

        MVP: returns the full schema.  When databases grow large, this
        will filter entities by keyword matching or embeddings.
        """
        # TODO: implement keyword / embedding-based filtering for large schemas
        return format_schema_for_llm(schema)
