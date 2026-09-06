
# MVP Development Plan — Agentic Database Interface

## 0. MVP Definition

### Goal

Build an API-first backend where a user can connect a SQL database and interact with its data using natural language.

Core flow:

```text
User Request
     ↓
FastAPI
     ↓
LangGraph Agent
     ↓
Schema Context
     ↓
Groq / GPT-OSS-120B
     ↓
SQL
     ↓
SQL Validation
     ↓
Capability Layer
     ↓
Database Connector
     ↓
Target Database
     ↓
Result Verification
     ↓
Natural-language Response
```

### MVP supports

* SQL database connection
* Automatic schema discovery
* Manual schema upload
* Schema enrichment/descriptions
* Natural-language → SQL
* READ / CREATE / UPDATE / DELETE
* SQL validation
* Query execution
* Result interpretation
* Execution history
* API access

### Explicitly out of scope

* [ ] ❌ Authentication/RBAC
* [ ] ❌ Frontend
* [ ] ❌ Voice
* [ ] ❌ NoSQL execution
* [ ] ❌ ERP/CRM/ITSM integrations
* [ ] ❌ MCP
* [ ] ❌ Multi-agent architecture
* [ ] ❌ Vector database
* [ ] ❌ Redis/Kafka
* [ ] ❌ Kubernetes
* [ ] ❌ Long-term memory

---

# 1. Technology Stack

| Component                    | Technology                                        |
| ---------------------------- | ------------------------------------------------- |
| Language                     | **Python 3.x**                              |
| API                          | **FastAPI**                                 |
| Agent orchestration          | **LangGraph**                               |
| Agent tools                  | **LangChain**                               |
| LLM platform                 | **Groq**                                    |
| Primary LLM                  | **`openai/gpt-oss-120b`**                 |
| Optional agentic model       | **`groq/compound`**                       |
| Optional security classifier | **`meta-llama/llama-prompt-guard-2-86m`** |
| Data models                  | **Pydantic**                                |
| SQL connectivity             | **SQLAlchemy**                              |
| SQL validation/parsing       | **SQLGlot**                                 |
| Platform metadata DB         | **SQLite3**                                 |
| Initial target DB            | **PostgreSQL**                              |
| Testing                      | **pytest**                                  |
| Package management           | **uv**                                      |
| Containerization             | **Docker**                                  |

Groq's GPT-OSS-120B supports tool use and structured outputs, making it suitable for the structured agent flow we are designing.

---

# 2. Overall Architecture

```text
                         ┌──────────────┐
                         │    Client    │
                         │ REST / API   │
                         └──────┬───────┘
                                │
                                ▼
                         ┌──────────────┐
                         │   FastAPI    │
                         └──────┬───────┘
                                │
                                ▼
                    ┌──────────────────────┐
                    │    Agent Runtime     │
                    │      LangGraph       │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │    LLM Provider      │
                    │       Groq           │
                    │                      │
                    │ GPT-OSS-120B         │
                    │ Compound (optional)  │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │     Agent Tools      │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   Capability Layer   │
                    └──────────┬───────────┘
                               │
                               ▼
                    ┌──────────────────────┐
                    │   Connector Layer    │
                    └──────────┬───────────┘
                               │
                    ┌──────────┴───────────┐
                    ▼                      ▼
              PostgreSQL              Future DBs
```

And separately:

```text
Database
   │
   ▼
Schema Discovery
   │
   ▼
Canonical Schema
   │
   ▼
SQLite
   │
   ▼
Schema Retrieval
   │
   ▼
Schema → Text
   │
   ▼
LLM
```

---

# Phase 1 — Project Foundation

### Objective

Create the basic application and establish clean module boundaries.

### Tasks

* [x] Initialize Git repository
* [x] Configure Python
* [x] Configure `uv`
* [x] Configure FastAPI
* [x] Configure Pydantic
* [x] Configure LangGraph
* [x] Configure LangChain
* [x] Configure Groq SDK
* [x] Configure SQLAlchemy
* [x] Configure SQLGlot
* [x] Configure pytest
* [x] Add `.env` configuration
* [x] Add application configuration
* [x] Add logging
* [x] Add basic exception handling
* [x] Add Docker configuration

### Suggested structure

```text
app/
├── api/
│   ├── routes/
│   └── schemas/
│
├── agent/
│   ├── graph.py
│   ├── state.py
│   ├── nodes.py
│   ├── prompts.py
│   └── tools.py
│
├── llm/
│   ├── base.py
│   └── groq.py
│
├── schema/
│   ├── models.py
│   ├── discovery/
│   ├── parser.py
│   ├── registry.py
│   ├── retrieval.py
│   └── formatter.py
│
├── capabilities/
│   ├── base.py
│   ├── schema.py
│   └── database.py
│
├── connectors/
│   ├── base.py
│   └── sql/
│       ├── base.py
│       └── postgresql.py
│
├── storage/
│   ├── models.py
│   └── repositories.py
│
├── execution/
│   ├── executor.py
│   ├── validator.py
│   └── verifier.py
│
└── main.py
```

---

# Phase 2 — Platform Metadata Database

### Objective

Create the internal SQLite database.

**Important:** SQLite stores information **about connected databases**, not their business data.

```text
                    Our Platform
                         │
                       SQLite
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
     Connections      Schemas       Executions
```

### Initial tables

```text
connections
schemas
entities
fields
relationships
executions
```

### `connections`

```text
id
name
database_type
connection_metadata
status
created_at
updated_at
```

### `schemas`

```text
id
connection_id
version
schema_json
discovery_status
created_at
updated_at
```

### `entities`

Represents:

```text
SQL → table
NoSQL → collection
```

### `fields`

Represents:

```text
SQL → column
NoSQL → field
```

### Tasks

* [x] Create SQLite DB
* [x] Create migrations
* [x] Create models
* [x] Create repositories
* [x] Implement CRUD for metadata
* [x] Implement schema versioning

For the MVP, keep the canonical schema primarily as **JSON inside SQLite** rather than over-normalizing it.

---

# Phase 3 — LLM Provider Layer

This layer should be introduced early.

### Objective

Prevent the application from becoming tightly coupled to Groq.

```text
LangGraph
    │
    ▼
LLMProvider
    │
    ▼
Groq
    │
    ├── GPT-OSS-120B
    ├── Compound
    └── Prompt Guard
```

### Interface

Conceptually:

```python
class LLMProvider:

    generate()
    generate_structured()
```

The implementation:

```text
LLMProvider
     ↓
GroqProvider
     ↓
Groq API
```

### Tasks

* [x] Create `LLMProvider` interface
* [x] Implement Groq provider
* [x] Configure GPT-OSS-120B
* [x] Add structured output support
* [x] Add model configuration
* [x] Add timeout handling
* [x] Add retry handling
* [x] Add token/usage logging

### Model roles

**GPT-OSS-120B**

Primary model for:

```text
intent understanding
schema reasoning
SQL generation
tool selection
structured responses
```

**Compound**

Keep optional. It is not the primary database-agent model because our architecture relies on custom database tools, while Groq's current Compound system has restrictions around user-provided tools.

**Prompt Guard**

Do not add initially.

Introduce only if security testing demonstrates a meaningful requirement.

---

# Phase 4 — Connector Layer

### Objective

Create the database abstraction.

```text
Capability
     │
     ▼
Connector Interface
     │
     └── PostgreSQL
```

### Connector responsibilities

The connector knows:

* how to connect
* how to discover schema
* how to execute SQL
* how to handle transactions
* how to normalize results
* how to handle database errors

### Interface

```python
class DatabaseConnector:

    connect()
    disconnect()

    discover_schema()

    execute()
    begin()
    commit()
    rollback()
```

### Tasks

* [x] Define connector interface
* [x] Implement PostgreSQL connector
* [x] Connection testing
* [x] Connection lifecycle
* [x] Query execution
* [x] Transaction handling
* [x] Error normalization
* [x] Timeout handling
* [x] Result normalization

---

# Phase 5 — Schema Discovery

This is a **core MVP feature**.

### Objective

Automatically understand the connected database.

```text
PostgreSQL
    │
    ▼
Schema Discovery Engine
    │
    ├── schemas
    ├── tables
    ├── columns
    ├── types
    ├── PK
    ├── FK
    ├── indexes
    ├── constraints
    └── relationships
    │
    ▼
Canonical Schema
```

### SQL metadata

Capture at minimum:

```text
Database
Schema
Table
Column
Data type
Nullable
Default
Primary key
Foreign key
Unique
Indexes
Relationships
```

### Tasks

* [x] PostgreSQL introspection
* [x] Extract schemas
* [x] Extract tables
* [x] Extract columns
* [x] Extract types
* [x] Extract PKs
* [x] Extract FKs
* [x] Extract indexes
* [x] Extract constraints
* [x] Build relationships
* [x] Build canonical schema
* [x] Store schema
* [x] Version schema
* [x] Record discovery errors

---

# Phase 6 — Canonical Schema Model

This is where we prepare for **SQL + NoSQL compatibility**.

The MVP executes SQL only, but the schema model must not be SQL-specific.

```text
Canonical Schema
│
├── database
├── namespace
├── entities
│     ├── name
│     ├── description
│     └── fields
│
└── relationships
```

SQL:

```text
entity = table
field  = column
```

NoSQL later:

```text
entity = collection
field  = document field
```

### Example

```json
{
  "entity": "customers",
  "type": "table",
  "description": "Customer accounts",
  "fields": [
    {
      "name": "id",
      "type": "integer",
      "primary_key": true,
      "description": "Unique customer identifier"
    }
  ]
}
```

### Tasks

* [x] Define Pydantic canonical schema
* [x] Define entity model
* [x] Define field model
* [x] Define relationship model
* [x] Define database metadata
* [x] Validate schema
* [x] Version schema

---

# Phase 7 — Schema Enrichment

### Objective

Allow users to add the information that the database itself doesn't know.

Example:

```text
cust_sts

Technical:
VARCHAR(20)

Business:
Current lifecycle status.

Allowed:
ACTIVE
INACTIVE
SUSPENDED
```

### Support descriptions for:

* [x] Database
* [x] Schema
* [x] Table
* [x] Column
* [x] Relationship

### Additional metadata

* [x] Business meaning
* [x] Allowed values
* [x] Examples
* [x] Important constraints

### APIs

```text
GET  /connections/{id}/schema

PATCH /schema/entities/{id}

PATCH /schema/fields/{id}
```

---

# Phase 8 — Manual Schema Import

### Objective

Provide fallback when automatic discovery doesn't work.

```text
Automatic Discovery
       │
       ├── Success → Save
       │
       └── Failure
              ↓
       Request schema file
              ↓
        JSON / Plain Text
              ↓
        LLM extraction
              ↓
       Structured Schema
              ↓
         Validation
              ↓
            Save
```

### Tasks

* [ ] Upload JSON
* [ ] Upload TXT
* [ ] Parse content
* [ ] Extract schema information
* [ ] Send to GPT-OSS-120B
* [ ] Require structured output
* [ ] Validate with Pydantic
* [ ] Detect missing fields
* [ ] Present errors
* [ ] Persist approved schema

### Critical rule

The LLM **never directly writes arbitrary schema data into storage**.

```text
File
 ↓
LLM
 ↓
Structured proposal
 ↓
Pydantic validation
 ↓
Persist
```

---

# Phase 9 — Schema-to-Text Engine

This is the bridge between your schema system and LLM.

### Objective

Convert canonical schema into optimized text.

```text
Canonical Schema
       ↓
Schema Formatter
       ↓
LLM Context
```

Example:

```text
DATABASE: ecommerce

TABLE: customers
DESCRIPTION: Stores customer accounts.

COLUMNS:
id
TYPE: integer
PRIMARY KEY: yes
DESCRIPTION: Unique customer identifier

email
TYPE: varchar
DESCRIPTION: Customer email

TABLE: orders
DESCRIPTION: Customer orders.

COLUMNS:
id
TYPE: integer
PRIMARY KEY: yes

customer_id
TYPE: integer
REFERENCES: customers.id
```

### Tasks

* [x] Build formatter
* [x] Include descriptions
* [x] Include relationships
* [x] Include constraints
* [x] Include allowed values
* [x] Optimize token usage
* [x] Add schema filtering

---

# Phase 10 — Schema Retrieval

Don't eventually send the entire database to the LLM.

```text
User Request
     ↓
Relevant Schema Retrieval
     ↓
Relevant tables/columns
     ↓
Schema Text
     ↓
LLM
```

For the first MVP:

> If the database is small, send the full schema.

Then implement filtering once correctness is established.

### Tasks

* [x] Identify relevant entities
* [x] Retrieve relevant schema
* [x] Include related tables
* [x] Format retrieved schema
* [x] Test context size

No vector database is required initially.

---

# Phase 11 — Agent Tools

Agent tools are the **interfaces LangGraph exposes to the LLM**.

They should be thin.

```text
LLM
 │
 ▼
LangGraph
 │
 ▼
Tool
 │
 ▼
Capability
```

Initial tools:

```text
get_schema
search_schema
generate_sql
validate_sql
execute_sql
```

Potential CRUD-level tools later:

```text
read_data
create_data
update_data
delete_data
```

### Important

Tools should **not contain database implementation logic**.

Bad:

```text
Tool → PostgreSQL directly
```

Good:

```text
Tool
 ↓
Capability
 ↓
Connector
 ↓
PostgreSQL
```

### Tasks

* [x] Define tool contracts
* [x] Implement schema tools
* [x] Implement SQL tools
* [x] Structured tool inputs
* [x] Structured tool outputs
* [x] Error handling
* [x] Tool execution tests

---

# Phase 12 — Capability Layer

This is the **core abstraction owned by our product**.

It should not depend on LangChain.

```text
Agent Tools
     ↓
Capability Layer
     ↓
Connector Layer
```

### Initial capabilities

```text
SchemaCapability
QueryCapability
DataCapability
```

### Example

```text
QueryCapability.execute()
       ↓
PostgresConnector.execute()
```

Later:

```text
OrderCapability.cancel()
       ↓
ERPConnector
```

This is what allows the system to eventually move beyond databases.

### Tasks

* [x] Define capability interfaces
* [x] Implement schema capability
* [x] Implement read capability
* [x] Implement create capability
* [x] Implement update capability
* [x] Implement delete capability
* [x] Implement query capability
* [x] Keep framework independent

---

# Phase 13 — LangGraph Agent

### Objective

Create the actual reasoning workflow.

```text
                    User Request
                         │
                         ▼
                  Understand Intent
                         │
                         ▼
                  Get Schema Context
                         │
                         ▼
                    Generate SQL
                         │
                         ▼
                   Validate SQL
                         │
                  ┌──────┴──────┐
                  │             │
                Valid         Invalid
                  │             │
                  ▼             ▼
               Execute       Correct
                  │
                  ▼
                Verify
                  │
                  ▼
              Respond
```

### Agent state

```text
user_request
intent
schema_context
plan
generated_sql
validation_result
execution_result
verification_result
final_response
```

### Tasks

* [x] Define state
* [x] Define graph
* [x] Implement nodes
* [x] Add GPT-OSS-120B
* [x] Add tools
* [x] Add schema context
* [x] Add SQL generation
* [x] Add validation
* [x] Add execution
* [x] Add verification
* [x] Add error path
* [x] Add clarification path

---

# Phase 14 — SQL Generation

### Example

User:

> “Show me customers who haven't ordered in the last 90 days.”

Agent receives:

```text
User request
+
Relevant schema
+
SQL rules
```

GPT-OSS-120B produces structured output:

```json
{
  "sql": "SELECT ...",
  "explanation": "...",
  "tables_used": ["customers", "orders"]
}
```

### Tasks

* [x] SQL generation prompt
* [x] Structured output
* [x] PostgreSQL dialect
* [x] Schema-aware generation
* [x] Table/column validation
* [ ] SQL correction loop
* [x] Generation tests

---

# Phase 15 — SQL Validation

**Never execute raw LLM output directly.**

```text
LLM
 ↓
SQL
 ↓
SQLGlot
 ↓
Validation
 ↓
Execution
```

Validate:

* [x] Syntax
* [x] Tables
* [x] Columns
* [x] Database dialect
* [x] Multiple statements
* [x] Dangerous operations
* [ ] Query complexity
* [x] Result limits

### Example

```text
Generated:
DELETE FROM customers;

Validator:
⚠ destructive
⚠ no WHERE clause
→ confirmation required
```

---

# Phase 16 — CRUD Execution

Implement:

### READ

```text
"Show active customers."
```

### CREATE

```text
"Create a customer named John."
```

### UPDATE

```text
"Change John's email."
```

### DELETE

```text
"Delete customer 123."
```

### Tasks

* [x] SELECT
* [x] INSERT
* [x] UPDATE
* [x] DELETE
* [x] Transaction handling
* [x] Affected-row detection
* [x] Confirmation for destructive actions
* [x] Verification

---

# Phase 17 — Execution & Verification

Don't stop after executing SQL.

```text
Generate
   ↓
Validate
   ↓
Execute
   ↓
Verify
   ↓
Respond
```

For UPDATE:

```text
UPDATE customers...
       ↓
Rows affected = 1
       ↓
SELECT updated record
       ↓
Verify
```

### Execution record

```text
execution_id
connection_id
user_request
generated_sql
status
rows_affected
duration
error
created_at
```

### Tasks

* [x] Execution IDs
* [x] Execution status
* [x] Query timing
* [x] Rows affected
* [x] Error capture
* [x] Verification
* [x] Execution history

---

# Phase 18 — API

### Connection

```http
POST /connections
```

### Test

```http
POST /connections/{id}/test
```

### Discover

```http
POST /connections/{id}/discover
```

### Schema

```http
GET /connections/{id}/schema
```

### Upload schema

```http
POST /connections/{id}/schema/import
```

### Update schema

```http
PATCH /schema/{id}
```

### Agent interaction

```http
POST /interactions
```

Example:

```json
{
  "connection_id": "db_123",
  "message": "Show customers who haven't ordered in 90 days"
}
```

### Execution

```http
GET /executions/{id}
```

---

# Phase 19 — Testing

Testing should be heavily focused on **agent correctness**, not just conventional unit tests.

### Schema

* [ ] Simple database
* [ ] Multiple schemas
* [ ] Complex relationships
* [ ] Composite keys
* [ ] Constraints
* [ ] Missing metadata
* [ ] Unusual names
* [ ] Large schema

### Natural language

* [ ] Simple SELECT
* [ ] JOIN
* [ ] Aggregation
* [ ] Filtering
* [ ] Sorting
* [ ] INSERT
* [ ] UPDATE
* [ ] DELETE

### Ambiguity

```text
"Update John."
```

Should result in clarification when multiple Johns exist.

### Failure

* [ ] DB unavailable
* [ ] Invalid credentials
* [ ] Schema discovery failure
* [ ] Invalid SQL
* [ ] Unknown table
* [ ] Unknown column
* [ ] Query timeout
* [ ] LLM failure
* [ ] Malformed schema upload

---

# Phase 20 — Security Baseline

Even though **authentication/RBAC is explicitly out of MVP**, some execution safety is mandatory.

### Must have

* [ ] SQL parser
* [ ] Query timeout
* [ ] Result-size limit
* [ ] Multiple-statement blocking
* [ ] Dangerous SQL detection
* [ ] DELETE confirmation
* [ ] UPDATE-without-WHERE detection
* [ ] Transaction handling
* [ ] Credential isolation
* [ ] No database credentials exposed to LLM

### Prompt Guard

Keep this optional:

```text
User
 ↓
Prompt Guard
 ↓
LangGraph
```

Only introduce it if testing shows that it materially improves protection against prompt injection. Groq describes Prompt Guard as a lightweight model specifically intended for detecting malicious prompts.

---

# Final MVP Architecture

After all phases, the system should look like this:

```text
                         CLIENT
                           │
                           ▼
                       FastAPI
                           │
                           ▼
                  ┌────────────────┐
                  │   LangGraph    │
                  │ Agent Runtime  │
                  └───────┬────────┘
                          │
                          ▼
                  ┌────────────────┐
                  │ LLM Provider   │
                  │     Groq       │
                  │                │
                  │ GPT-OSS-120B   │
                  └───────┬────────┘
                          │
                          ▼
                  ┌────────────────┐
                  │ Agent Tools    │
                  └───────┬────────┘
                          │
                          ▼
                  ┌────────────────┐
                  │  Capabilities  │
                  └───────┬────────┘
                          │
                          ▼
                  ┌────────────────┐
                  │   Execution    │
                  │ SQLGlot +      │
                  │ validation     │
                  └───────┬────────┘
                          │
                          ▼
                  ┌────────────────┐
                  │   Connector    │
                  │  SQLAlchemy    │
                  └───────┬────────┘
                          │
                          ▼
                     PostgreSQL


     ┌─────────────────────────────────────────┐
     │          Schema Intelligence            │
     │                                         │
     │ Discovery → Canonical Schema → SQLite  │
     │       ↓                                 │
     │ Schema Retrieval → Text Formatter       │
     └─────────────────────────────────────────┘
```

## Developer's core implementation order

If the team wants the **shortest path to a working prototype**, don't implement all 20 phases sequentially. Build in these milestones:

```text
M1  Foundation + SQLite
 ↓
M2  PostgreSQL Connector
 ↓
M3  Automatic Schema Discovery
 ↓
M4  Schema Registry + Descriptions
 ↓
M5  Groq / GPT-OSS-120B
 ↓
M6  Schema → Text
 ↓
M7  LangGraph + Tools
 ↓
M8  Natural Language → SQL
 ↓
M9  SQL Validation + Execution
 ↓
M10 CRUD + Verification
 ↓
M11 API completion
 ↓
M12 Testing / Hardening
```

**The first meaningful demo should happen around M8:**

> Connect PostgreSQL → automatically discover schema → ask a natural-language question → LLM receives schema as text → generates SQL → system validates it → executes it → returns the result.

Everything after that improves **reliability, CRUD coverage, safety, and developer usability** rather than changing the fundamental architecture.
