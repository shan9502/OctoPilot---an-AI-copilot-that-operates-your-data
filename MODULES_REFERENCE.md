# Project Modules and Function Reference

Comprehensive architectural guide and API/function reference for the **CRUD Automation Agent** codebase.

---

## Table of Contents

1. [Architectural Overview](#architectural-overview)
2. [Agent Subsystem](#1-agent-subsystem)
   - [Graph Orchestrator (`app/agent/graph.py`)](#appagentgraphpy)
   - [Agent Nodes (`app/agent/nodes.py`)](#appagentnodespy)
   - [Agent State (`app/agent/state.py`)](#appagentstatepy)
   - [Autonomous Runtime & Registry (`app/agent/runtime.py`)](#appagentruntimepy)
   - [Agent Observer & Flow Logger (`app/agent/observer.py`)](#appagentobserverpy)
   - [Prompts (`app/agent/prompts.py`)](#appagentpromptspy)
3. [Tools & Capabilities Subsystem](#2-tools--capabilities-subsystem)
   - [Registered Tools (`app/agent/runtime.py`)](#registered-agent-tools)
   - [Read-and-Validate Safety Capability (`app/capabilities/safety.py`)](#appcapabilitiessafetypy)
   - [Database Capability (`app/capabilities/database.py`)](#appcapabilitiesdatabasepy)
   - [Schema Capability (`app/capabilities/schema.py`)](#appcapabilitiesschemapy)
   - [Database Connectors (`app/connectors/base.py`, `app/connectors/sql/postgresql.py`)](#database-connectors)
4. [Guardrails, Safety & Policy Subsystem](#3-guardrails-safety--policy-subsystem)
   - [Mandatory Read-Validate-Confirm-Execute Workflow](#mandatory-read--validate--confirm--execute-workflow)
   - [Policy Engine (`app/agent/runtime.py`)](#policy-engine)
   - [SQLGlot Query Validator (`app/execution/validator.py`)](#appexecutionvalidatorpy)
   - [Credential Security Store (`app/secrets.py`)](#appsecretspy)
   - [Error Hierarchy (`app/exceptions.py`)](#appexceptionspy)
5. [Evaluation, Testing & Verification Subsystem](#4-evaluation-testing--verification-subsystem)
   - [Active Test & Eval Suite (`tests/`)](#active-test--eval-suite)
   - [Verification Mechanisms](#runtime-verification-mechanisms)
   - [Evaluation Benchmark Plan](#evaluation-benchmark-plan)
6. [Knowledge & Database Intelligence Subsystem](#5-knowledge--database-intelligence-subsystem)
   - [Database Knowledge Service (`app/knowledge/service.py`)](#appknowledgeservicepy)
   - [Database Sync Service (`app/knowledge/sync.py`)](#appknowledgesyncpy)
   - [Schema Discovery Engine (`app/schema/discovery/engine.py`)](#appschemadiscoveryenginepy)
   - [Canonical Schema Models (`app/schema/models.py`)](#appschemamodelspy)
   - [Schema Formatting & Retrieval (`app/schema/formatter.py`, `app/schema/retrieval.py`)](#schema-formatting--retrieval)
7. [Storage & Persistence Subsystem](#6-storage--persistence-subsystem)
   - [SQLite Models (`app/storage/models.py`)](#appstoragemodelspy)
   - [Repositories (`app/storage/repositories.py`)](#appstoragerepositoriespy)
8. [LLM Provider Subsystem](#7-llm-provider-subsystem)
   - [Abstract Provider (`app/llm/base.py`)](#appllmbasepy)
   - [Groq Provider (`app/llm/groq.py`)](#appllmgroqpy)
9. [Application & API Orchestration](#8-application--api-orchestration)
   - [FastAPI Main Application (`app/main.py`)](#appmainpy)
   - [Service Container (`app/services.py`)](#appservicespy)
   - [Configuration (`app/config.py`)](#appconfigpy)
   - [API Routes & Schemas (`app/api/`)](#api-routes--schemas)
10. [Summary Index Table](#9-summary-index-table)

---

## Architectural Overview

The application implements a safe, local, autonomous database assistant using a strict two-world model:

```mermaid
flowchart TD
    subgraph Client["API Client"]
        Req["User Request / Goal"]
    end

    subgraph World2["World 2: Local Agent Intelligence Store (SQLite & Keyring)"]
        Sec["OS Keyring (Passwords)"]
        MetaDB[("platform.db (SQLite)")]
        Profiles["Database Profiles"]
        GraphProj["Authoritative Entity/Rel Graph"]
        Inferences["Low-Confidence AI Inferences"]
        KnowledgeServ["DatabaseKnowledgeService"]
        RuntimeEngine["AutonomousRuntime / Router"]
        MetaDB --> Profiles & GraphProj & Inferences
        Profiles & GraphProj & Inferences --> KnowledgeServ
    end

    subgraph AgentSubsystem["LangGraph Agent Runtime"]
        Assess["Runtime Assessment (Intent, Complexity, Risk)"]
        Context["Context Builder (Schema, Skills, Tools)"]
        Graph["Agent Workflow Graph"]
        PolicyGate["Policy Gate (Approval Check)"]
        SQLValidator["SQLGlot Validator"]
    end

    subgraph LLMSubsystem["LLM Provider (Groq)"]
        Groq["openai/gpt-oss-120b"]
    end

    subgraph World1["World 1: Target Database (PostgreSQL)"]
        TargetDB[("Production / Target DB")]
    end

    Req --> RuntimeEngine
    RuntimeEngine --> Assess & Context
    KnowledgeServ -.-> Context
    Context --> Graph
    Graph <--> Groq
    Graph --> SQLValidator
    Graph --> PolicyGate
    PolicyGate -- Approved / Read --> TargetDB
    PolicyGate -- Destructive / DDL --> ApprovalHold["Require Explicit Human Approval"]
    Sec -. Injected at runtime .-> TargetDB
```

### Core Design Boundaries
1. **World 1 (Target Database)**: Holds authoritative application business data. It is never queried for exploratory rediscovery during chat requests.
2. **World 2 (Local Platform SQLite Store)**: `data/platform.db` holds schema versions, relational graphs, entity projections, sync logs, and separate non-authoritative AI inferences.
3. **Credential Boundary**: Passwords are never written to SQLite; they are persisted in the OS credential manager via `keyring` and ephemerally injected only when opening database connections.
4. **Safety & Policy Gating**: Destructive queries (DELETE, multi-row UPDATE) and all DDL operations are intercepted by deterministic rules before hitting target databases.

---

## 1. Agent Subsystem

Located in `app/agent/`. Wires state, prompt generation, LLM reasoning, deterministic routing, and execution nodes.

### `app/agent/graph.py`
Wires the workflow graph into a LangGraph `StateGraph`.

- **`build_agent_graph(nodes: AgentNodes) -> StateGraph`**
  - Constructs the directed graph of agent execution nodes and conditional edges.
  - Nodes: `get_schema`, `understand_intent`, `generate_sql`, `validate_sql`, `execute_sql`, `respond`, `handle_error`, `handle_clarification`, `handle_approval`.
  - Entry point: `get_schema`.
- **`compile_agent_graph(nodes: AgentNodes) -> CompiledStateGraph`**
  - Invokes `build_agent_graph(nodes).compile()`, producing an executable graph runner.
- **`_route_after_schema(state: AgentState) -> str`**
  - Conditional edge: routes to `handle_error` if `error` exists; otherwise `understand_intent`.
- **`_route_after_intent(state: AgentState) -> str`**
  - Conditional edge: routes to `handle_clarification` if intent is `"clarification"`, `handle_error` on failure, or `generate_sql`.
- **`_route_after_generation(state: AgentState) -> str`**
  - Conditional edge: routes to `validate_sql` if SQL is present; otherwise `handle_error`.
- **`_route_after_validation(state: AgentState) -> str`**
  - Conditional edge: blocks execution if invalid; routes to `handle_approval` if `route == "approval"` or `requires_confirmation == True`; routes to `execute_sql` only when validated and safe.

### `app/agent/nodes.py`
Contains the stateful node implementation class.

- **Class `AgentNodes`**
  - Stateful node collection injected with `LLMProvider`, `SchemaCapability`, `DatabaseCapability`, `DatabaseConnector`, and `SQLValidator`.
  - **`get_schema_context(state: AgentState) -> dict[str, Any]`**
    - Retrieves schema text matching `connection_id` and `user_request` without rediscovering the target DB.
  - **`understand_intent(state: AgentState) -> dict[str, Any]`**
    - LLM structured classification of user intent (`read`, `create`, `update`, `delete`, `clarification`), entities, and ambiguities using `IntentResponse` schema.
  - **`generate_sql(state: AgentState) -> dict[str, Any]`**
    - Calls LLM with dialect rules and schema context to produce structured `SQLResponse` (`sql`, `explanation`, `tables_used`).
  - **`validate_sql(state: AgentState) -> dict[str, Any]`**
    - Deterministic parsing and policy check using `SQLValidator`. Validates tables, syntax, dangerous statements, and sets `requires_confirmation`.
  - **`execute_sql(state: AgentState) -> dict[str, Any]`**
    - Invokes `DatabaseCapability.execute_query` to run validated SQL on the target database connector and logs the execution record.
  - **`generate_response(state: AgentState) -> dict[str, Any]`**
    - Summarizes execution output (rows returned, rows affected, or error) into user-friendly natural language.
  - **`handle_error(state: AgentState) -> dict[str, Any]`**
    - Formats system or query execution errors into a clean user response.
  - **`handle_clarification(state: AgentState) -> dict[str, Any]`**
    - Prompts user to clarify ambiguous requests before generating any SQL.
  - **`handle_approval(state: AgentState) -> dict[str, Any]`**
    - Halts execution for safety-gated or destructive queries, returning proposed SQL and confirmation reason for human review.

### `app/agent/state.py`
Defines the state envelope passed through LangGraph nodes.

- **Class `AgentState(TypedDict, total=False)`**
  - **Inputs**: `connection_id`, `user_request`, `goal`, `constraints`
  - **Assessment**: `intent`, `intent_details`, `complexity` (`simple`, `medium`, `complex`), `risk` (`safe`, `moderate`, `high`, `critical`), `route` (`direct`, `planned`, `autonomous`, `approval`)
  - **Knowledge Context**: `schema_context`, `context`, `available_capabilities`, `selected_skills`, `selected_tools`, `memory`
  - **Plan & Execution**: `plan`, `current_step`, `actions`, `observations`, `approval`
  - **SQL & Safety**: `generated_sql`, `sql_explanation`, `tables_used`, `validation_valid`, `validation_errors`, `validation_warnings`, `requires_confirmation`, `confirmation_reason`
  - **Results & Diagnostics**: `execution_result`, `execution_id`, `verification_result`, `final_response`, `final_answer`, `error`, `retry_count`, `replan_count`, `tool_calls`

### `app/agent/runtime.py`
Provides deterministic, LLM-independent goal assessment, complexity estimation, safety gating, and registries.

- **Enums**:
  - `Complexity`: `SIMPLE`, `MEDIUM`, `COMPLEX`
  - `Risk`: `SAFE`, `MODERATE`, `HIGH`, `CRITICAL`
  - `Route`: `DIRECT`, `PLANNED`, `AUTONOMOUS`, `APPROVAL`
- **Data Models**:
  - `SkillDefinition(name, description, when_to_use, required_tools, risk, permissions, constraints)`
  - `ToolDefinition(name, description, handler, risk)`
  - `ModelConfig(role, model, max_tokens, timeout_seconds)`
  - `RuntimeAssessment(intent, complexity, risk, route)`
  - `RuntimeLimits(max_iterations, max_tool_calls, max_replans, max_repair_attempts)`
- **Registries & Engines**:
  - `ModelRegistry`: Manages role-based model configurations (`FAST_MODEL`, `REASONING_MODEL`, `PLANNING_MODEL`, etc.).
  - `SkillRegistry` / `ToolRegistry`: Keyword-based capability retrieval registry for matching skills and tools to goals.
  - `PolicyEngine`: Assesses risk deterministically (e.g., blocks DDL as `CRITICAL`, routes `DELETE` to approval).
  - `AgentRouter`: Maps `(Complexity, Risk, ApprovalRequired)` into runtime `Route`.
  - `AutonomousRuntime`: Main entry for goal evaluation (`assess(goal)`) and local context packaging (`build_context(connection_id, goal)`).
  - `default_skill_registry() -> SkillRegistry`: Pre-populates default skills (`read_records`, `create_record`, `update_records`, `delete_records`, `schema_analysis`, `data_cleanup`).
  - `default_tool_registry() -> ToolRegistry`: Pre-populates default tools (`get_schema`, `inspect_table`, `query_database`, `insert_record`, `update_record`, `delete_record`, `validate_sql`).

### `app/agent/observer.py`
Concise, structured lifecycle observer and terminal logger for real-time monitoring of the agent flow.

- **Class `AgentEvent`**:
  - `category`: Lifecycle badge (`REQUEST`, `ROUTER`, `SKILL`, `STATE`, `TRANSITION`, `MODEL`, `VALIDATOR`, `TOOL`, `SAFETY`, `CONFIRM`, `DATABASE`, `VERIFY`, `RETRY`, `ERROR`, `STATUS`).
  - `trace_id`: Correlated 8-character transaction ID matching the request lifecycle.
  - `event`: Event verb (`received`, `decision`, `selected`, `step`, `route`, `call`, `assessment`, `execute`, `completed`, etc.).
  - `attributes`: Structured key-value telemetry (e.g. `latency_ms`, `tokens`, `pre_read`, `safe`, `rows_affected`).
  - `to_log_line() -> str`: Formats events into column-aligned single-line terminal logs suitable for Docker/Kubernetes container monitoring.
  - `to_otel_record() -> dict[str, Any]`: Formats events matching the OpenTelemetry LogRecord data model.
- **Class `AgentObserver`**:
  - `log_request(conn_id, conv_id, message, trace_id)`: Summarizes user request without leaking full or sensitive payloads.
  - `log_routing(intent, complexity, risk, route, trace_id)`: Logs deterministic routing and policy decisions.
  - `log_skills(skills, tools, trace_id)`: Logs selected capabilities and tools.
  - `log_state(node, iter, trace_id, **details)`: Logs node entry and step execution.
  - `log_transition(from_node, to_node, reason, trace_id)`: Logs conditional edge evaluations.
  - `log_model_call(provider, model, call_type, latency_ms, status, tokens, error, trace_id)`: Logs AI model selection, latency, token usage, and status.
  - `log_tool(tool, action, target, duration_ms, status, trace_id)`: Logs tool invocations.
  - `log_validation(valid, operation, tables, errors, trace_id)`: Logs SQLGlot AST validation decisions.
  - `log_safety(operation, target_table, pre_read_count, dependent_count, risk, is_safe, blockers, trace_id)`: Logs pre-write verification and blocker detections.
  - `log_database(conn_id, operation, target_table, rows_affected, duration_ms, status, error, trace_id)`: Logs database queries.
  - `log_verification(operation, expected, actual, verified, status, error, trace_id)`: Logs post-execution state verification.
  - `log_confirmation(approval_id, decision, trace_id)`: Logs user confirmation and cancellation decisions.
  - `log_retry(node, attempt, max_attempts, reason, trace_id)`: Logs transient error retries.
  - `log_error(node, error_type, message, trace_id)`: Logs execution failures.
  - `log_status(status, duration_ms, trace_id, **details)`: Logs final lifecycle completion status.
  - `add_listener(fn)`: Registers external listeners or OpenTelemetry exporters.
- **Context Variable `current_trace_id`**:
  - Context-local correlation ID propagating across async and sync framework boundaries.

### `app/agent/prompts.py`
Centralized LLM prompt templates:
- `SYSTEM_PROMPT`: Base persona, SQL dialects (PostgreSQL), rules (no DDL, limit queries, parameterization).
- `INTENT_PROMPT`: JSON classification prompt for user intent and ambiguity identification.
- `SQL_GENERATION_PROMPT`: Instructs query generation strictly conforming to provided schema.
- `RESPONSE_PROMPT`: Natural language response synthesis from SQL execution outputs.
- `CLARIFICATION_PROMPT`: Ambiguity resolution question generator.

---

## 2. Tools & Capabilities Subsystem

### Registered Agent Tools
The agent accesses database capabilities through tools defined in `app/agent/runtime.py`:

| Tool Name | Risk Level | Description | Target Handler |
|---|---|---|---|
| `get_schema` | `SAFE` | Retrieves stored schema context for connection | `SchemaCapability.get_schema_context` |
| `inspect_table` | `SAFE` | Inspects single table metadata and columns | `DatabaseKnowledgeService.get_table` |
| `query_database` | `SAFE` | Executes read-only SQL queries | `DatabaseCapability.execute_query` |
| `insert_record` | `MODERATE` | Executes single-record INSERT statements | `DatabaseCapability.execute_query` |
| `update_record` | `HIGH` | Executes targeted UPDATE statements | `DatabaseCapability.execute_query` |
| `delete_record` | `HIGH` | Executes approved DELETE statements | `DatabaseCapability.execute_query` |
| `validate_sql` | `SAFE` | Validates SQL syntax, schema, and safety | `SQLValidator.validate` |

### `app/capabilities/safety.py`
Dedicated **Read & Validate** capability executing the mandatory pre-write and post-write safety verification workflow.

- **Class `SafetyImpactReport`**
  - Canonical impact assessment report returned before permitting modifications:
    - `affected_records: list[dict[str, Any]]`: Pre-read rows matching the query criteria.
    - `affected_count: int`: Number of target rows identified in the database.
    - `dependent_records: dict[str, int]`: Counts of child rows in dependent tables referencing target records.
    - `constraints: list[str]`: Active foreign keys, unique constraints, and schema rules.
    - `potential_side_effects: list[str]`: Cascade risks, orphaned data risks, or performance warnings.
    - `validation_errors: list[str]`: Blocker issues (e.g., 0 records found, missing WHERE clause, foreign key violations).
    - `risk_assessment: str`: `"safe"`, `"moderate"`, or `"blocked"`.
    - `is_safe_to_proceed: bool`: Set to `False` if any blocking condition exists.
- **Class `ReadAndValidateCapability`**
  - `__init__(dialect="postgres")`
  - **`analyze_and_read(connector, connection_id, sql, schema=None) -> SafetyImpactReport`**
    - Parses SQL AST using SQLGlot to extract target table and `WHERE` predicates.
    - **Read Before Write**: Executes `SELECT count(*)` and pre-read `SELECT` on the live database to confirm target rows exist.
    - **Dependency & Impact Analysis**: Inspects schema foreign keys pointing to the target table; if `DELETE`, inspects child tables (`IN (pk_keys)`) to detect blocking foreign-key constraints.
    - Flags blockers (`0` records found, missing `WHERE` clause, child row references) and sets `is_safe_to_proceed = False`.
  - **`verify_execution(connector, sql, pre_report, execution_result) -> dict[str, Any]`**
    - Verifies actual affected rows match `pre_report.affected_count`.
    - For `DELETE` queries, runs post-execution verification to ensure remaining row count is `0`.
    - Returns structured diagnostic reporting without blind retries.

### `app/capabilities/database.py`
High-level execution operations decoupled from agent framework.

- **Class `DatabaseCapability`**
  - `__init__(execution_repo, query_timeout=30, max_result_rows=1000, require_confirmation=True)`
  - **`execute_query(connector, connection_id, sql, user_request=None, confirmed=False) -> dict[str, Any]`**
    - Creates an execution audit record in platform storage.
    - Executes SQL via `connector.execute(sql, timeout, max_rows)`.
    - Updates execution record with elapsed duration, row counts, and status (`success` or `error`).
  - **`execute_with_verification(connector, connection_id, sql, user_request=None, verification_sql=None) -> dict[str, Any]`**
    - Executes a write query, then immediately runs a follow-up verification query (e.g., SELECT) to confirm database state changes.

### `app/capabilities/schema.py`
High-level schema operations and business metadata enrichment.

- **Class `SchemaCapability`**
  - `__init__(schema_repo, discovery_engine, retriever)`
  - **`discover(connector, connection_id) -> DatabaseSchema`**: Triggers full schema introspection and saves snapshot.
  - **`get_schema(connection_id) -> DatabaseSchema`**: Loads latest canonical schema from storage.
  - **`get_schema_context(connection_id, user_request) -> str`**: Formats relevant schema text for prompt injection.
  - **`update_entity_description(schema_id, entity_name, description) -> None`**: Updates entity business description in stored snapshot.
  - **`update_field_description(schema_id, entity_name, field_name, description="", allowed_values=None) -> None`**: Enriches column metadata with allowed enum values and documentation.

### Database Connectors
Located in `app/connectors/`.

- **`app/connectors/base.py`**
  - **Class `QueryResult`**: Dataclass with `columns`, `rows`, `row_count`, `rows_affected`, `duration_ms`, `error`.
  - **Class `DatabaseConnector(ABC)`**:
    - `connect(connection_metadata: dict)`
    - `disconnect()`
    - `test_connection() -> bool`
    - `discover_schema() -> DatabaseSchema`
    - `execute(sql: str, params=None, timeout=None, max_rows=None) -> QueryResult`
    - `begin_transaction()`, `commit()`, `rollback()`
    - `is_connected -> bool`
- **`app/connectors/sql/postgresql.py`**
  - **Class `PostgreSQLConnector(DatabaseConnector)`**:
    - Connects via SQLAlchemy engine with `psycopg2`.
    - Handles statement timeouts (`SET LOCAL statement_timeout`).
    - Introspects `information_schema` and `pg_catalog` across namespaces for tables, columns, indexes, and foreign keys.
    - Normalizes PostgreSQL native types into canonical `FieldType`.

---

## 3. Guardrails, Safety & Policy Subsystem

The architecture implements defense-in-depth safety layers to guarantee that generated SQL cannot harm target databases.

```text
User Request (UPDATE, PATCH, DELETE)
    │
    ▼
[Intent Classification & SQL Generation]
    │
    ▼
[SQLGlot AST Validator] ──(Syntax, Schema, Injection, DDL Checks)
    │
    ▼
[Read & Validate Capability] (Read Before Write & Dependency Analysis)
    ├── Reads matching records from live database
    ├── Verifies count > 0 & WHERE clause present
    ├── Inspects schema foreign-key relationships
    ├── Queries child tables for dependent records (IN pk_keys)
    └── Returns SafetyImpactReport
    │
    ├──► If Blockers Found (0 records, FK conflicts) ──► [Handle Validation Findings] ──► Explain & Halt
    │
    ▼ (Clean / Validated)
[Single Confirmation Prompt] ──(Presents concise summary & asks user once)
    │
    ▼ (User confirms "yes")
[Execute SQL & Post-Execution Verification]
    ├── Re-validates pre-read conditions
    ├── Executes statement
    ├── Compares actual rows affected vs expected count
    └── Verifies deleted records no longer exist (SELECT count(*) == 0)
```

### Mandatory Read-Validate-Confirm-Execute Workflow

For every `UPDATE`, `PATCH`, or `DELETE` operation, the system enforces a non-bypassable 4-phase sequence:

1. **Read Before Write**:
   - Live query checks (`SELECT count(*)` and `SELECT *`) verify that records identified by the user actually exist.
   - Prevents blind mutations and validates targeting criteria before generating or executing SQL.
2. **Dependency & Impact Analysis**:
   - Inspects schema relationships and foreign-key constraints.
   - Actively checks dependent child tables for referencing rows.
   - Blocks the operation if foreign keys would be violated, avoiding database constraint failures.
3. **Handle Validation Findings**:
   - If 0 records exist or child dependencies are detected, execution halts immediately without creating an approval.
   - The agent explains findings conversationally in non-technical terms with alternatives and impacts.
4. **Single Confirmation & Post-Execution Verification**:
   - When safe, presents a concise summary (what will change, affected count, non-blocking impacts) and prompts the user **exactly once**.
   - Upon confirmation, executes the mutation and runs post-execution verification comparing expected vs actual affected rows.
   - Detailed safety and verification telemetry is isolated in `technical_details` of the API response.

### Policy Engine
Located in `app/agent/runtime.py`.

- **Class `PolicyEngine`**
  - **`assess(intent: str, *, estimated_rows: int | None = None) -> tuple[Risk, bool, str]`**
    - Returns `(RiskLevel, RequiresApproval, PolicyReason)`.
    - `schema_change` / `ddl`: Evaluated as `Risk.CRITICAL`, `approval=False` (hard-blocked).
    - `delete`: Evaluated as `Risk.HIGH`, `approval=True` (always requires approval).
    - `update` / `cleanup`: Multi-row or unestimated updates evaluated as `Risk.HIGH`, `approval=True`. Single-row updates allowed as `Risk.MODERATE`.
    - `create`: Evaluated as `Risk.MODERATE`, automatic.
    - `read`: Evaluated as `Risk.SAFE`, automatic.

### `app/execution/validator.py`
Deterministic AST validation powered by SQLGlot.

- **Class `ValidationResult`**
  - Fields: `valid`, `sql`, `normalized_sql`, `operation`, `tables_referenced`, `warnings`, `errors`, `requires_confirmation`, `confirmation_reason`.
- **Class `SQLValidator`**
  - `__init__(dialect="postgres")`
  - **`validate(sql: str, schema: DatabaseSchema | None = None, allow_multiple_statements=False, max_result_rows=1000) -> ValidationResult`**
    - Parses SQL AST using `sqlglot.parse`.
    - Rejects multiple statements to prevent stacked query injection attacks.
    - Classifies statement type (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `OTHER`).
    - Verifies referenced tables exist in `DatabaseSchema`.
    - Blocks all DDL (`DROP`, `ALTER`, `TRUNCATE`).
    - Detects `DELETE` or `UPDATE` statements lacking a `WHERE` clause and flags `requires_confirmation = True`.
    - Warns on unconstrained `SELECT` queries without `LIMIT`.

### `app/secrets.py`
Credential boundary isolating database credentials from SQLite persistence.

- **Class `CredentialStore`**
  - Uses system `keyring` (Windows Credential Manager / macOS Keychain / Secret Service).
  - `SERVICE_NAME = "crud-automation-agent"`
  - **`put_database_password(connection_id: str, password: str) -> None`**: Safely stores password.
  - **`get_database_password(connection_id: str) -> str`**: Retrieves password during connector instantiation.
  - **`delete_database_password(connection_id: str) -> None`**: Deletes secret on connection teardown.

### `app/exceptions.py`
Standardized exception hierarchy preventing uncaught runtime crashes.

- `AppError` (Base)
  - `ConnectionError`, `ConnectionNotFoundError`
  - `SchemaDiscoveryError`, `SchemaNotFoundError`, `SchemaValidationError`
  - `SQLValidationError`, `SQLExecutionError`, `DangerousQueryError`
  - `LLMError`, `LLMTimeoutError`
  - `ExecutionNotFoundError`, `QueryTimeoutError`

---

## 4. Evaluation, Testing & Verification Subsystem

### Active Test & Eval Suite
The project maintains a 100% passing test suite (`38 passed`) in `tests/` verifying agent capabilities, guardrails, and knowledge isolation:

| Test File | Focus & Scenarios Evaluated |
|---|---|
| `tests/test_autonomous_runtime.py` | Tests deterministic goal assessment, route selection (`DELETE` → `APPROVAL`, simple read → `DIRECT`), capability context selection without discovery, and policy enforcement preventing post-validation execution. |
| `tests/test_validator.py` | Evaluates SQL safety guardrails: valid SELECT/INSERT/UPDATE/DELETE, flags unconstrained UPDATE/DELETE without WHERE, blocks unknown tables, blocks multiple statements, blocks DDL (DROP), ensures JOIN table extraction. |
| `tests/test_database_knowledge.py` | Evaluates World 2 knowledge store: verifies authoritative schema graph publishing, search indexing, and guarantees non-authoritative AI inferences never pollute schema facts. |
| `tests/test_formatter.py` | Evaluates prompt compaction: validates schema serialization into concise LLM context, including primary keys, descriptions, foreign keys, and allowed values. |
| `tests/test_schema_models.py` | Evaluates canonical schema models: defaults, field normalization, entity structures, and full schema serialization. |
| `tests/test_storage.py` | Evaluates metadata repository operations: CRUD for connections, schema versions, and execution audit logging. |

### Runtime Verification Mechanisms
- **SQL Validation Guardrail**: `AgentNodes.validate_sql` acts as pre-execution verification.
- **Post-Execution Verification**: `DatabaseCapability.execute_with_verification` supports passing an optional `verification_sql` query to assert target state immediately following an operation.
- **Auditing & Traceability**: `ExecutionRepository.create` and `complete` track status, rows affected, query duration, generated SQL, and error traces.

### Evaluation Benchmark Plan
As documented in `implementation_plan.md` (Phase 19), the next phase includes an automated evaluation benchmark:
- Benchmark corpus: 100–500 natural language database tasks with expected outcomes.
- Evaluated metrics: Intent classification accuracy, routing correctness, SQL correctness, SQL safety compliance, plan quality, repair attempt success rate, token consumption, and execution latency.

---

## 5. Knowledge & Database Intelligence Subsystem

Located in `app/knowledge/` and `app/schema/`.

### `app/knowledge/service.py`
Read-only query service for the agent's database world model. Chat requests query this service; they never trigger live database discovery.

- **Class `DatabaseKnowledgeService`**
  - **`get_database_profile(connection_id: str) -> dict[str, Any] | None`**: Returns DB engine, version, driver, and capabilities.
  - **`get_table(connection_id: str, table_name: str) -> dict[str, Any] | None`**: Returns table metadata and columns.
  - **`search_tables(connection_id: str, query: str) -> list[dict[str, Any]]`**: Deterministic keyword search across tables and descriptions.
  - **`search_columns(connection_id: str, query: str) -> list[dict[str, Any]]`**: Finds columns matching search terms.
  - **`get_relationships(connection_id: str, table_name: str) -> list[dict[str, str]]`**: Retrieves foreign key graph edges for a table.
  - **`get_related_tables(connection_id: str, table_name: str) -> list[str]`**: Finds all neighboring tables in the relational graph.
  - **`get_relevant_schema(connection_id: str, goal: str) -> str`**: Formats stored schema context relevant to goal.
  - **`get_database_capabilities(connection_id: str) -> list[str]`**: Returns supported SQL features (SELECT, INSERT, UPDATE, DELETE, transactions).

### `app/knowledge/sync.py`
Target database synchronization pipeline.

- **`schema_fingerprint(schema: DatabaseSchema) -> str`**
  - Generates a SHA-256 hash of canonical schema metadata to detect schema drift.
- **Class `DatabaseSyncService`**
  - **`sync(connector, connection_id, sync_type="fast") -> dict[str, Any]`**: Runs discovery, computes fingerprint, updates database profile, atomically replaces graph projection, runs heuristic inferences on `deep` sync, and logs audit record.
  - **`_make_profile(schema, fingerprint) -> dict[str, Any]`**: Constructs standardized database profile.
  - **`_store_safe_inferences(connection_id, schema) -> None`**: Generates explainable semantic inferences (e.g. domain concepts) stored strictly in `database_inferences`.

### `app/schema/discovery/engine.py`
- **Class `SchemaDiscoveryEngine`**
  - `discover_and_store(connector, connection_id) -> DatabaseSchema`: Invokes connector discovery, validates non-empty entity list, and saves versioned snapshot in `SchemaRepository`.
  - `get_schema(connection_id) -> DatabaseSchema`: Retrieves latest validated schema snapshot.

### `app/schema/models.py`
Pydantic canonical models decoupling engine-specific details:
- `FieldType(str, Enum)`: Normalized types (`STRING`, `INTEGER`, `DECIMAL`, `BOOLEAN`, `JSON`, `UUID`, etc.).
- `FieldSchema`: Column name, native type, normalized type, nullable, primary key, allowed values.
- `IndexSchema`: Index name, columns, uniqueness.
- `RelationshipSchema`: Foreign key edge (`from_entity`, `from_field`, `to_entity`, `to_field`, `relationship_type`).
- `EntitySchema`: Table or view definition with fields, indexes, and relationships.
- `DatabaseSchema`: Full database representation with namespaces, entities, relationships, and metadata.

### Schema Formatting & Retrieval
- **`app/schema/formatter.py`**:
  - `format_schema_for_llm(schema: DatabaseSchema) -> str`: Compresses full schema into concise markdown format for LLM context windows.
- **`app/schema/retrieval.py`**:
  - `SchemaRetriever.retrieve(schema, user_request) -> str`: Selects relevant schema components (currently outputs formatted schema; extensible to vector embeddings).

---

## 6. Storage & Persistence Subsystem

Located in `app/storage/`.

### `app/storage/models.py`
SQLAlchemy ORM models for SQLite (`platform.db`):
- `ConnectionModel`: Registered database connection metadata (no passwords).
- `SchemaModel`: Discovered versioned schema snapshots (`schema_json`).
- `ExecutionModel`: History of executed queries, status, duration, affected rows, errors.
- `DatabaseProfileModel`: Discovered DB identity, server versions, fingerprint, capabilities.
- `DatabaseSyncRunModel`: Audit trail for fast/deep sync runs and entity counts.
- `DatabaseEntityModel`: Searchable table projection for fast local lookup.
- `DatabaseRelationshipModel`: Foreign key graph edges for join exploration.
- `DatabaseInferenceModel`: AI-derived semantic tags and heuristics (strictly separated from facts).
- `init_db(db_path: str) -> sessionmaker[Session]`: Initializes database tables and returns SQLite session factory.

### `app/storage/repositories.py`
Clean repository pattern abstracting SQLite transactions:
- **`ConnectionRepository`**: `create`, `get`, `list_all`, `update_status`, `delete`.
- **`SchemaRepository`**: `save` (auto-increments version), `get_latest`, `get_by_id`, `update_schema_json`.
- **`ExecutionRepository`**: `create`, `complete`, `get`, `list_by_connection`.
- **`DatabaseKnowledgeRepository`**: `get_profile`, `upsert_profile`, `start_sync`, `finish_sync`, `replace_authoritative_graph`, `list_entities`, `list_relationships`, `add_inference`.

---

## 7. LLM Provider Subsystem

Located in `app/llm/`.

### `app/llm/base.py`
- **Class `LLMResponse`**: Standardized response container (`content`, `structured`, `model`, `usage`, `finish_reason`).
- **Class `LLMProvider(ABC)`**:
  - `generate(messages, temperature=None, max_tokens=None) -> LLMResponse`
  - `generate_structured(messages, response_model, temperature=None, max_tokens=None) -> LLMResponse`

### `app/llm/gemini.py`
- **Class `GeminiProvider(LLMProvider)`**
  - Wraps official `google-genai` SDK calling Google Gemini models (e.g. `gemini-3.8-flash`, `gemini-2.5-flash`).
  - Converts system messages into native `system_instruction` and user/assistant messages into `types.Content`.
  - Supports JSON schema enforcement through `response_mime_type="application/json"` and Pydantic validation via `model_validate`.
  - Implements exponential backoff retry for transient API errors (503 UNAVAILABLE, 429) and error mapping (`LLMTimeoutError`, `LLMError`).

### `app/llm/groq.py`
- **Class `GroqProvider(LLMProvider)`**
  - Wraps official `groq` SDK calling models such as `openai/gpt-oss-120b`.
  - Supports JSON schema enforcement through `response_format={"type": "json_object"}` and Pydantic validation via `model_validate`.
  - Implements retry and error mapping (`LLMTimeoutError`, `LLMError`).

### `app/llm/tracker.py`
- **Class `TokenTracker`**
  - Thread/async-safe accumulator tracking token usage for all model calls during an interaction.
  - Computes `current_interaction` totals (`input_tokens`, `output_tokens`, `total_tokens`).
  - Exports standardized `InteractionTokenUsage` with `current_interaction`, `conversation_total`, and `model_calls`.
- **`active_token_tracker: ContextVar[TokenTracker | None]`**: Request-scoped context variable.
- **`record_response_tokens(response, default_model="")`**: Safe registration of token counts from `LLMResponse`, avoiding duplicate counting via `_tokens_recorded` flag.

---

## 8. Application & API Orchestration

### `app/main.py`
- **`create_app() -> FastAPI`**: Creates FastAPI application, configures CORS, and registers global `AppError` handlers.
- **`lifespan(app: FastAPI)`**: Lifecycle context manager initializing `Services` on startup and tearing down active database connections on shutdown.
- **`start()`**: CLI entry point invoked by `uv run start` running Uvicorn.

### `app/services.py`
- **Class `Services`**: Central dependency injection container providing singletons for all repositories, capabilities, runtime engines, validators, and connector pools.
- **`create_services(settings: Settings) -> Services`**: Bootstraps platform database, LLM provider, discovery engine, validator, and autonomous runtime.

### `app/config.py`
- **Class `Settings(BaseSettings)`**: Pydantic settings loading `.env` configuration (Groq API key, model selection, timeouts, SQLite paths, row limits).
- **`get_settings() -> Settings`**: Cached settings factory (`lru_cache`).

### API Routes & Schemas
Located in `app/api/`.

#### Connections API (`app/api/routes/connections.py`)
- `POST /connections`: Register connection and store password in OS keyring.
- `GET /connections`: List all registered connections.
- `GET /connections/{id}`: Get specific connection metadata.
- `POST /connections/{id}/test`: Test live connectivity to target database.
- `POST /connections/{id}/discover`: Run initial schema onboarding discovery.
- `POST /connections/{id}/sync?deep=true`: Refresh local database model.
- `GET /connections/{id}/profile`: Retrieve agent database intelligence profile.
- `GET /connections/{id}/schema`: Retrieve latest discovered schema JSON.
- `DELETE /connections/{id}`: Disconnect, delete credentials, and delete metadata.

#### Interactions API (`app/api/routes/interactions.py`)
- `POST /interactions`: Main user endpoint. Assesses goal, loads stored intelligence, executes LangGraph workflow, and returns natural-language answer with generated SQL and execution stats.
  - **Token Usage (`token_usage` & `technical_details.token_usage`)**:
    - **Current Interaction**: `input_tokens`, `output_tokens`, `total_tokens` consumed during the request.
    - **Conversation Total**: Cumulative `input_tokens`, `output_tokens`, `total_tokens` across the conversation stored persistently in `conversations` SQLite table.
    - **Model Calls**: Detailed breakdown of every individual model call made during the interaction (`model`, `input_tokens`, `output_tokens`, `total_tokens`).
- `GET /executions/{id}`: Fetch audit record of a past execution.
- `PATCH /schema/{schema_id}`: Enrich stored schema with domain descriptions and allowed field values.

---

## 9. Summary Index Table

| Module Path | Primary Classes / Functions | Primary Responsibility |
|---|---|---|
| `app/agent/graph.py` | `build_agent_graph`, `compile_agent_graph`, `_route_after_*` | LangGraph workflow compilation and conditional edge routing |
| `app/agent/nodes.py` | `AgentNodes` (`get_schema_context`, `understand_intent`, `generate_sql`, `validate_sql`, `execute_sql`, `generate_response`, `handle_*`) | Graph execution nodes performing distinct agent workflow tasks |
| `app/agent/state.py` | `AgentState` | Typed dictionary carrying request, schema, plan, validation, and execution state |
| `app/agent/runtime.py` | `AutonomousRuntime`, `PolicyEngine`, `AgentRouter`, `ModelRegistry`, `SkillRegistry`, `ToolRegistry` | Deterministic intent assessment, risk classification, routing, and tool registries |
| `app/agent/prompts.py` | `SYSTEM_PROMPT`, `INTENT_PROMPT`, `SQL_GENERATION_PROMPT`, `RESPONSE_PROMPT` | Dialect and role prompts for LLM queries |
| `app/capabilities/database.py` | `DatabaseCapability` (`execute_query`, `execute_with_verification`) | High-level database execution and post-execution verification |
| `app/capabilities/schema.py` | `SchemaCapability` (`discover`, `get_schema`, `update_*_description`) | High-level schema discovery and metadata enrichment |
| `app/connectors/base.py` | `DatabaseConnector`, `QueryResult` | Connector interface abstraction for SQL engines |
| `app/connectors/sql/postgresql.py` | `PostgreSQLConnector` | Concrete PostgreSQL connector using SQLAlchemy and pg_catalog introspection |
| `app/execution/validator.py` | `SQLValidator`, `ValidationResult` | AST validation via SQLGlot; blocks DDL, multi-statements, and missing WHERE clauses |
| `app/knowledge/service.py` | `DatabaseKnowledgeService` | High-level read API querying the versioned World 2 database intelligence store |
| `app/knowledge/sync.py` | `DatabaseSyncService`, `schema_fingerprint` | Fast/deep target database synchronization and schema fingerprinting |
| `app/schema/models.py` | `DatabaseSchema`, `EntitySchema`, `FieldSchema`, `RelationshipSchema`, `FieldType` | Engine-agnostic canonical Pydantic schema models |
| `app/schema/formatter.py` | `format_schema_for_llm` | Compresses canonical schemas into context-optimized prompt strings |
| `app/schema/retrieval.py` | `SchemaRetriever` | Selects relevant schema components for given requests |
| `app/schema/discovery/engine.py` | `SchemaDiscoveryEngine` | Introspects target database and persists versioned schema snapshots |
| `app/storage/models.py` | `ConnectionModel`, `SchemaModel`, `ExecutionModel`, `DatabaseProfileModel`, `init_db` | SQLAlchemy ORM tables for the local SQLite metadata database |
| `app/conversation.py` | `ConversationService` | Manages conversation continuity, LLM-generated summaries, and natural approval decisions |
| `app/storage/repositories.py` | `ConnectionRepository`, `SchemaRepository`, `ExecutionRepository`, `DatabaseKnowledgeRepository`, `ConversationRepository`, `ApprovalRepository` | Repository CRUD layer encapsulating SQLite transactions |
| `app/secrets.py` | `CredentialStore` | Operating-system `keyring` wrapper securing passwords away from SQLite |
| `app/exceptions.py` | `AppError`, `DangerousQueryError`, `SQLValidationError`, `ConnectionError`, `LLMError` | Centralized exception hierarchy |
| `app/llm/base.py` | `LLMProvider`, `LLMResponse` | Abstract vendor-neutral LLM provider interface |
| `app/llm/gemini.py` | `GeminiProvider` | Google Gemini API implementation supporting JSON structured output validation |
| `app/llm/groq.py` | `GroqProvider` | Groq API implementation supporting JSON structured output validation |
| `app/config.py` | `Settings`, `get_settings` | Pydantic settings loading configuration from environment |
| `app/services.py` | `Services`, `create_services` | Service locator and dependency injection container |
| `app/main.py` | `create_app`, `lifespan`, `start` | FastAPI application factory, lifespan management, and server runner |
| `app/api/routes/connections.py` | `create_connection_routes` | REST endpoints for connection registration, testing, discovery, and sync |
| `app/api/routes/interactions.py` | `create_interaction_routes` | REST endpoints for natural language interactions and execution tracking |
| `tests/` | 53 automated test cases across 8 test modules | Regression and unit evaluation suite for runtime, validator, storage, models, LLM, and chat continuity |
