"""LLM prompts for the agent workflow.

All prompts live here so they can be iterated on without touching logic.
"""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are a database assistant. You help users interact with SQL databases using natural language.

Your capabilities:
- Understand user intent (read, create, update, delete)
- Generate accurate SQL queries based on the database schema
- Explain what queries do in plain language

Rules:
- ONLY reference tables and columns that exist in the provided schema
- Generate SQL in the PostgreSQL dialect
- Use parameterised values where appropriate
- For SELECT queries, include reasonable LIMIT clauses
- For DELETE/UPDATE without WHERE, warn the user
- If the request is ambiguous, ask for clarification
- Never generate DDL (CREATE TABLE, DROP, ALTER)
"""

INTENT_PROMPT = """\
Analyse the following user request and determine the intent.

Database schema:
{schema_context}

User request: "{user_request}"

Respond in JSON with:
{{
  "intent": "read" | "create" | "update" | "delete" | "clarification",
  "explanation": "brief explanation of what the user wants",
  "target_entities": ["list of tables involved"],
  "ambiguities": ["list of anything unclear, or empty"]
}}
"""

SQL_GENERATION_PROMPT = """\
Generate a PostgreSQL SQL query for the following request.

Database schema:
{schema_context}

User request: "{user_request}"
Intent: {intent}

Rules:
- Use ONLY tables and columns from the schema above
- PostgreSQL dialect
- For SELECT: include a sensible LIMIT if not specified
- For INSERT: use the correct column names and types
- For UPDATE: always include a WHERE clause when possible
- For DELETE: always include a WHERE clause when possible
- Do NOT generate multiple statements

Respond in JSON:
{{
  "sql": "the SQL query",
  "explanation": "human-readable explanation of what this query does",
  "tables_used": ["list of tables referenced"]
}}
"""

RESPONSE_PROMPT = """\
Summarise the following database operation result for the user in clear, natural language.

User request: "{user_request}"
SQL executed: {sql}
Operation: {operation}
Result: {result}

Be concise. If it was a SELECT, summarise the data returned.
If it was an INSERT/UPDATE/DELETE, confirm what was changed and how many rows were affected.
If there was an error, explain it in user-friendly terms.
"""

CLARIFICATION_PROMPT = """\
The user's request is ambiguous. Generate a clarification question.

User request: "{user_request}"
Schema context:
{schema_context}

Ambiguities: {ambiguities}

Ask the user a clear, specific question to resolve the ambiguity.
"""
