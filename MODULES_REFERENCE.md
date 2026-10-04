# Project Modules and Function Reference

Comprehensive architectural guide and API/function reference for the **CRUD Automation Agent** codebase.

---

## Table of Contents

1. [Architectural Overview](#1-architectural-overview)
2. [Agent Subsystem](#2-agent-subsystem)
   - [Graph Orchestrator (`app/agent/graph.py`)](#appagentgraphpy)
   - [Agent Nodes (`app/agent/nodes.py`)](#appagentnodespy)
   - [Agent State (`app/agent/state.py`)](#appagentstatepy)
   - [Autonomous Runtime & Registry (`app/agent/runtime.py`)](#appagentruntimepy)
   - [Agent Observer & Flow Logger (`app/agent/observer.py`)](#appagentobserverpy)
   - [Prompts (`app/agent/prompts.py`)](#appagentpromptspy)
3. [Autonomous Analytics & Visualization Subsystem (`app/analytics/`)](#3-autonomous-analytics--visualization-subsystem)
   - [Canonical Analytics Schemas (`app/analytics/schemas.py`)](#appanalyticsschemaspy)
   - [Semantic Data Profiler (`app/analytics/profiler.py`)](#appanalyticsprofilerpy)
   - [Deterministic Analytics Engine (`app/analytics/engine.py`)](#appanalyticsenginepy)
   - [Intelligent Visualization Selector (`app/analytics/selector.py`)](#appanalyticsselectorpy)
   - [Analytics Contract Validator (`app/analytics/validator.py`)](#appanalyticsvalidatorpy)
4. [Tools & Capabilities Subsystem](#4-tools--capabilities-subsystem)
   - [Registered Tools (`app/agent/runtime.py`)](#registered-agent-tools)
   - [Result Normalization Layer (`app/connectors/normalization.py`)](#appconnectorsnormalizationpy)
   - [Comparison Semantics Layer (`app/capabilities/comparison.py`)](#appcapabilitiescomparisonpy)
   - [Read-and-Validate Safety Capability (`app/capabilities/safety.py`)](#appcapabilitiessafetypy)
   - [Database Capability (`app/capabilities/database.py`)](#appcapabilitiesdatabasepy)
   - [Schema Capability (`app/capabilities/schema.py`)](#appcapabilitiesschemapy)
   - [Database Connectors (`app/connectors/base.py`, `app/connectors/sql/postgresql.py`)](#database-connectors)
5. [Guardrails, Safety & Policy Subsystem](#5-guardrails-safety--policy-subsystem)
   - [Mandatory Read-Validate-Confirm-Execute Workflow](#mandatory-read--validate--confirm--execute-workflow)
   - [Policy Engine (`app/agent/runtime.py`)](#policy-engine)
   - [SQLGlot Query Validator (`app/execution/validator.py`)](#appexecutionvalidatorpy)
   - [Credential Security Store (`app/secrets.py`)](#appsecretspy)
   - [Error Hierarchy (`app/exceptions.py`)](#appexceptionspy)
6. [Evaluation, Testing & Verification Subsystem](#6-evaluation-testing--verification-subsystem)
   - [Active Test & Eval Suite (`tests/`)](#active-test--eval-suite)
   - [Runtime Verification Mechanisms](#runtime-verification-mechanisms)
   - [Evaluation Benchmark Plan](#evaluation-benchmark-plan)
7. [Knowledge & Database Intelligence Subsystem](#7-knowledge--database-intelligence-subsystem)
   - [Business Understanding & Domain Semantics (`app/knowledge/business_semantics.py`)](#appknowledgebusiness_semanticspy)
   - [Database Knowledge Service (`app/knowledge/service.py`)](#appknowledgeservicepy)
   - [Database Sync Service (`app/knowledge/sync.py`)](#appknowledgesyncpy)
   - [Schema Discovery Engine (`app/schema/discovery/engine.py`)](#appschemadiscoveryenginepy)
   - [Canonical Schema Models (`app/schema/models.py`)](#appschemamodelspy)
   - [Schema Formatting & Retrieval (`app/schema/formatter.py`, `app/schema/retrieval.py`)](#schema-formatting--retrieval)
8. [Storage, Conversation & Persistence Subsystem](#8-storage-conversation--persistence-subsystem)
   - [Conversation Continuity & Decisions (`app/conversation.py`)](#appconversationpy)
   - [SQLite Models (`app/storage/models.py`)](#appstoragemodelspy)
   - [Repositories (`app/storage/repositories.py`)](#appstoragerepositoriespy)
9. [LLM Provider Subsystem](#9-llm-provider-subsystem)
   - [Abstract Provider (`app/llm/base.py`)](#appllmbasepy)
   - [Gemini Provider (`app/llm/gemini.py`)](#appllmgeminipy)
   - [Groq Provider (`app/llm/groq.py`)](#appllmgroqpy)
   - [Token Usage Tracking (`app/llm/tracker.py`)](#appllmtrackerpy)
10. [Application & API Orchestration](#10-application--api-orchestration)
    - [FastAPI Main Application (`app/main.py`)](#appmainpy)
    - [Structured Logging (`app/logging.py`)](#apploggingpy)
    - [Service Container (`app/services.py`)](#appservicespy)
    - [Configuration (`app/config.py`)](#appconfigpy)
    - [API Routes & Schemas (`app/api/`)](#api-routes--schemas)
11. [Frontend Subsystem (React, Vite & TypeScript)](#11-frontend-subsystem)
    - [Frontend Architecture & Design System](#frontend-architecture--design-system)
    - [Application Coordinator (`frontend/src/App.tsx`)](#application-coordinator-frontendsrcapptsx)
    - [API Client Layer (`frontend/src/api.ts`)](#api-client-layer-frontendsrcapits)
    - [TypeScript Domain Contracts (`frontend/src/types.ts` & `frontend/src/types/analytics.ts`)](#typescript-domain-contracts-frontendsrctypests--frontendsrctypesanalyticsts)
    - [Component Ecosystem (`frontend/src/components/`)](#component-ecosystem-frontendsrccomponents)
    - [Analytics & Visualization UI Ecosystem (`frontend/src/components/analytics/`)](#analytics--visualization-ui-ecosystem-frontendsrccomponentsanalytics)
    - [Analytics Styling & Utility Foundations (`frontend/src/utils/`)](#analytics-styling--utility-foundations-frontendsrcutils)
12. [Summary Index Table](#12-summary-index-table)

---

## 1. Architectural Overview

The application implements a safe, local, autonomous database assistant using a strict two-world model with defense-in-depth safety, normalization, and business context:

```mermaid
flowchart TD
    subgraph Client["API Client / Frontend"]
        Req["User Request / Business Inquiry"]
    end

    subgraph World2["World 2: Local Agent Intelligence Store (SQLite & Keyring)"]
        Sec["OS Keyring (Passwords)"]
        MetaDB[("platform.db (SQLite)")]
        Profiles["Database Profiles"]
        GraphProj["Authoritative Entity/Rel Graph"]
        Semantics["Business Semantics & Context Engine"]
        Inferences["Low-Confidence AI Inferences"]
        KnowledgeServ["DatabaseKnowledgeService"]
        RuntimeEngine["AutonomousRuntime / Router"]
        ConvServ["ConversationService (Multi-Turn History)"]
        MetaDB --> Profiles & GraphProj & Inferences
        Profiles & GraphProj & Inferences --> KnowledgeServ
        Semantics --> KnowledgeServ
    end

    subgraph AgentSubsystem["LangGraph Agent Runtime"]
        Assess["Runtime Assessment (Intent, Complexity, Risk)"]
        Context["Context Builder (Schema, Semantics, Skills, Tools)"]
        Graph["Agent Workflow Graph"]
        PolicyGate["Policy Gate (Safety & Approval Check)"]
        SQLValidator["SQLGlot AST Validator"]
        ReadValidate["Read & Validate Capability (Pre-Write Read)"]
    end

    subgraph LLMSubsystem["LLM Provider (Groq / Gemini)"]
        Model["LLM: qwen/qwen3.8-27b | gemini-2.5-flash"]
        Tracker["TokenTracker (Per-turn & Cumulative)"]
    end

    subgraph NormalizationLayer["Connector & Normalization Boundary"]
        NormEngine["normalize_rows() / QueryResult"]
        SafeTypes["JSON-safe: ISO-8601, Decimal->Num, UUID, Safe Bytes, NULL"]
    end

    subgraph World1["World 1: Target Database (PostgreSQL)"]
        TargetDB[("Production / Target DB")]
    end

    Req --> ConvServ
    ConvServ --> RuntimeEngine
    RuntimeEngine --> Assess & Context
    KnowledgeServ -. Context .-> Context
    Context --> Graph
    Graph <--> Model
    Model -. Usage .-> Tracker
    Graph --> SQLValidator
    Graph --> PolicyGate
    PolicyGate -- Modifying SQL --> ReadValidate
    ReadValidate -- Pre-read Query --> TargetDB
    PolicyGate -- Clean Read --> TargetDB
    PolicyGate -- Destructive / DDL --> ApprovalHold["Require Explicit Human Approval"]
    TargetDB --> NormalizationLayer
    NormalizationLayer --> SafeTypes
    SafeTypes --> Graph
    Sec -. Injected at runtime .-> TargetDB
```

### Core Design Boundaries
1. **World 1 (Target Database)**: Holds authoritative application business data. It is never queried for exploratory rediscovery during chat requests.
2. **World 2 (Local Platform SQLite Store)**: `data/platform.db` holds schema versions, relational graphs, entity projections, sync logs, conversations, approvals, analytical artifacts, and separate non-authoritative AI inferences.
3. **Connector Normalization Boundary**: Raw database driver types (`date`, `datetime`, `Decimal`, `UUID`, `bytes`) are systematically transformed into standard JSON-safe and LLM-safe primitives at the connector exit boundary. Successful SQL executions are isolated from downstream persistence so audit logging issues never mask database query success.
4. **Credential Boundary**: Passwords are never written to SQLite; they are persisted in the OS credential manager via `keyring` and ephemerally injected only when opening database connections.
5. **Safety & Policy Gating**: Destructive queries (`DELETE`, multi-row `UPDATE`) and all DDL operations are intercepted by deterministic rules before hitting target databases, requiring mandatory pre-read validation and user confirmation.
6. **Autonomous Analytics & Evidence-Driven Visualizations**: When database queries yield tabular datasets with more than one record (`rowCount > 1`), the system executes a deterministic profiling, aggregation, and visual selection pipeline (`app/analytics/`) producing verifiable charts, KPIs, forecasts, and evidence-backed insights. Single records and simple lookups strictly suppress analytical views to eliminate UI clutter.

---

## 2. Agent Subsystem

Located in `app/agent/`. Wires state, prompt generation, LLM reasoning, deterministic routing, and execution nodes.

### `app/agent/graph.py`
Wires the workflow graph into a LangGraph `StateGraph`.

- **`build_agent_graph(nodes: AgentNodes) -> StateGraph`**
  - Constructs the directed graph of agent execution nodes and conditional edges.
  - Nodes: `get_schema`, `understand_intent`, `generate_sql`, `validate_sql`, `read_and_validate`, `execute_sql`, `process_analytics`, `respond`, `handle_error`, `handle_clarification`, `handle_approval`, `handle_validation_findings`.
  - Entry point: `get_schema`.
- **`compile_agent_graph(nodes: AgentNodes) -> CompiledStateGraph`**
  - Invokes `build_agent_graph(nodes).compile()`, producing an executable graph runner.
- **Routing Functions**:
  - `_route_after_schema(state: AgentState) -> str`: Routes to `handle_error` if `error` exists; otherwise `understand_intent`.
  - `_route_after_intent(state: AgentState) -> str`: Routes to `handle_clarification` if intent is `"clarification"`, `handle_error` on failure, or `generate_sql`.
  - `_route_after_generation(state: AgentState) -> str`: Routes to `validate_sql` if SQL is present; otherwise `handle_error`.
  - `_route_after_validation(state: AgentState) -> str`: Routes modifying operations (`UPDATE`, `DELETE`, `CTE`) to `read_and_validate`; routes approval-required operations to `handle_approval`; routes safe read queries directly to `execute_sql`. If validation fails, routes to `generate_sql` for repair (up to `max_repair_attempts`).
  - `_route_after_read_and_validate(state: AgentState) -> str`: 
    - If `has_validation_blockers` is `True` (e.g. `CONFIRMED_OVERLAP`, zero records found, foreign key blockers): routes to `handle_validation_findings → END`. Zero execution occurs.
    - If `requires_confirmation` is `True` or `overlap_status == "UNKNOWN"` or modifying operation: routes to `handle_approval → END`. Zero execution occurs on the initial turn; prompts user for explicit confirmation.
    - Otherwise (safe, non-modifying): routes to `execute_sql`.
  - `_route_after_execution(state: AgentState) -> str`: Routes successful queries to `process_analytics` for semantic data profiling and analytical visualization selection before concluding at `respond`.

### `app/agent/nodes.py`
Contains the stateful node implementation class, analytics processor, and verified result formatters.

- **Helper Function `format_verified_result(columns, rows, rows_affected=0, intent="") -> str`**
  - Renders verified database results cleanly when LLM response generation fails or when returning deterministic verification results.
  - Formats single records as clean key-value bullet lists.
  - Formats multi-record outputs as markdown tables with column headers and dividers.
- **Class `AgentNodes`**
  - Stateful node collection injected with `LLMProvider`, `SchemaCapability`, `DatabaseCapability`, `DatabaseConnector`, `SQLValidator`, and `ReadAndValidateCapability`.
  - **`get_schema_context(state: AgentState) -> dict[str, Any]`**: Retrieves schema and business context text matching `connection_id` and `user_request` without rediscovering the target DB.
  - **`understand_intent(state: AgentState) -> dict[str, Any]`**: LLM structured classification of user intent (`read`, `create`, `update`, `delete`, `clarification`), entities, and ambiguities using `IntentResponse` schema.
  - **`generate_sql(state: AgentState) -> dict[str, Any]`**: Calls LLM with dialect rules, business context, and schema context to produce structured `SQLResponse` (`sql`, `explanation`, `tables_used`).
  - **`validate_sql(state: AgentState) -> dict[str, Any]`**: Deterministic parsing and policy check using `SQLValidator`. Validates tables, syntax, dangerous statements, and sets `requires_confirmation`. Rejects static `CONFIRMED_OVERLAP` conflicting CTE branches.
  - **`read_and_validate(state: AgentState) -> dict[str, Any]`**: Mandatory Read Before Write, AST disjointness proof, and dependency impact analysis for modifying operations. Queries live data, computes `OverlapStatus`, and populates `safety_report`.
  - **`execute_sql(state: AgentState) -> dict[str, Any]`**:
    - **Defense-in-Depth Safety Enforcement**: Prior to invoking connector, asserts:
      1. `not has_validation_blockers` (blocks execution if safety blockers or `CONFIRMED_OVERLAP` exist).
      2. `validation_valid` (blocks execution if SQL failed validation).
      3. `requires_confirmation → confirmed is True` (blocks execution if user confirmation was required but not confirmed).
    - Executes validated SQL via `DatabaseCapability.execute_query`.
    - Logs raw execution output via `observer.log_raw_execution` and normalized results via `observer.log_normalized_result`.
    - Updates state with `execution_result`, `raw_execution_result`, and `normalized_result`.
    - Preserves `tool_error` separately if execution fails.
    - Runs post-execution safety verification when `safety_report` exists.
  - **`process_analytics(state: AgentState) -> dict[str, Any]`**:
    - **Single Record & Single Row Suppression**: If `not rows or len(rows) <= 1`, suppresses analytical views completely by returning `analytics_result: None`. Single-record lookups (such as employee profiles) and scalar results are delivered via natural language response without distracting KPI widgets or separate analytical containers.
    - **Autonomous Multi-Row Analytics**: For multi-record datasets (`len(rows) > 1`), matches capabilities and produces validated canonical artifacts:
      - Descriptive stats, median KPIs, and histograms (`statistical_analysis_skill`).
      - Holt-Winters time-series projections with 95% confidence intervals and estimation notes (`forecasting_skill`).
      - Time-series trends and percentage deltas (`time_series_analysis`).
      - Scatter plots and Pearson correlation strength (`correlation_analysis`).
      - Executive KPI summaries and anomaly outlier cards (`dashboard_skill`).
      - Intelligent visual selection via `VisualizationSelector` (Funnels, Geo Maps, Combo Charts, Heatmaps, Donut Charts, Horizontal Bars).
    - Returns `analytics_result: None` if no multi-row artifacts or insights are generated.
    - Enforces schema sanity, finite bounds, and provenance linkage via `AnalyticsValidator`.
  - **`generate_response(state: AgentState) -> dict[str, Any]`**:
    - Synthesizes execution output and verified analytics context (KPIs, evidence insights, forecast estimation disclaimers) into a natural, conversational response without robotic section headers.
    - **Evidence & Analytics Fallback**: If LLM response generation encounters an error or timeout on a successful query, it returns verified analytics findings and formatted database records directly via `format_verified_result`, recording `llm_error` and `response_generation_error` separately.
  - **`handle_error(state: AgentState) -> dict[str, Any]`**: Formats system or query execution errors into a clean user response, preserving `tool_error`.
  - **`handle_clarification(state: AgentState) -> dict[str, Any]`**: Prompts user to clarify ambiguous business requests before generating any SQL.
  - **`handle_approval(state: AgentState) -> dict[str, Any]`**: Halts execution for safety-gated or destructive queries, returning proposed SQL and confirmation reason for human review.
  - **`handle_validation_findings(state: AgentState) -> dict[str, Any]`**: Explains pre-write safety blockers conversationally without technical error traces.

### `app/agent/state.py`
Defines the state envelope passed through LangGraph nodes.

- **Class `AgentState(TypedDict, total=False)`**
  - **Inputs**: `trace_id`, `connection_id`, `user_request`, `goal`, `conversation_summary`, `constraints`
  - **Assessment**: `intent`, `intent_details`, `complexity` (`simple`, `medium`, `complex`), `risk` (`safe`, `moderate`, `high`, `critical`), `route` (`direct`, `planned`, `autonomous`, `approval`)
  - **Knowledge Context**: `schema_context`, `context`, `available_capabilities`, `selected_skills`, `selected_tools`, `memory`
  - **Plan & Execution**: `plan`, `current_step`, `actions`, `observations`, `approval`
  - **SQL & Safety**: `generated_sql`, `sql_explanation`, `tables_used`, `validation_valid`, `validation_errors`, `validation_warnings`, `requires_confirmation`, `confirmation_reason`, `safety_report`, `has_validation_blockers`
  - **Execution & Normalization**: `execution_result`, `raw_execution_result`, `normalized_result`, `execution_id`, `verification_result`, `analytics_result`, `data_profile`
  - **Response & Communication**: `final_response`, `final_answer`, `response_generation_error`
  - **Errors & Control**: `error`, `tool_error`, `llm_error`, `retry_count`, `repair_attempt`, `max_repair_attempts`, `replan_count`, `tool_calls`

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
  - `PolicyEngine`: Assesses risk deterministically (blocks DDL as `CRITICAL`, routes `DELETE` to approval).
  - `AgentRouter`: Maps `(Complexity, Risk, ApprovalRequired)` into runtime `Route`.
  - `AutonomousRuntime`: Main entry for goal evaluation (`assess(goal)`), local context packaging (`build_context(connection_id, goal)`), and autonomous analytics capability matching (`match_analytics_capabilities(goal, profile)`).
  - `default_skill_registry() -> SkillRegistry`: Pre-populates default skills (`read_records`, `create_record`, `update_records`, `delete_records`, `schema_analysis`, `data_cleanup`, `data_analysis_skill`, `statistical_analysis_skill`, `forecasting_skill`, `dashboard_skill`, `visualization_skill`).
  - `default_tool_registry() -> ToolRegistry`: Pre-populates default tools (`get_schema`, `inspect_table`, `query_database`, `insert_record`, `update_record`, `delete_record`, `validate_sql`, `query_data`, `aggregate_data`, `statistical_analysis`, `time_series_analysis`, `anomaly_detection`, `correlation_analysis`, `forecasting_prediction`, `chart_generation`).

### `app/agent/observer.py`
Concise, structured lifecycle observer and terminal logger for real-time monitoring of the agent flow.

- **Class `AgentEvent`**:
  - `category`: Lifecycle badge (`REQUEST`, `ROUTER`, `SKILL`, `STATE`, `TRANSITION`, `MODEL`, `VALIDATOR`, `REPAIR`, `TOOL`, `SAFETY`, `CONFIRM`, `DATABASE`, `RAW_EXEC`, `NORMALIZED`, `VERIFY`, `RESPONSE_ERR`, `RETRY`, `ERROR`, `STATUS`).
  - `trace_id`: Correlated 8-character transaction ID matching the request lifecycle.
  - `event`: Event verb (`received`, `decision`, `selected`, `step`, `route`, `call`, `validation_failed`, `assessment`, `execute`, `result`, `llm_failed`, `completed`, etc.).
  - `attributes`: Structured key-value telemetry (e.g. `latency_ms`, `tokens`, `repair_attempt`, `pre_read`, `safe`, `rows_affected`, `cols`, `row_count`).
  - `to_log_line() -> str`: Formats events into column-aligned single-line terminal logs suitable for Docker/Kubernetes container monitoring.
  - `to_otel_record() -> dict[str, Any]`: Formats events matching the OpenTelemetry LogRecord data model.
- **Class `AgentObserver`**:
  - `log_request(conn_id, conv_id, message, trace_id)`: Summarizes user request without leaking full or sensitive payloads.
  - `log_routing(intent, complexity, risk, route, trace_id)`: Logs deterministic routing and policy decisions.
  - `log_skills(skills, tools, trace_id)`: Logs selected capabilities and tools.
  - `log_state(node, iter, trace_id, **details)`: Logs node entry and step execution (including `repair_attempt`).
  - `log_transition(from_node, to_node, reason, trace_id)`: Logs conditional edge evaluations.
  - `log_model_call(provider, model, call_type, latency_ms, status, tokens, error, trace_id)`: Logs AI model selection, latency, token usage, and status.
  - `log_tool(tool, action, target, duration_ms, status, trace_id)`: Logs tool invocations.
  - `log_validation(valid, operation, tables, errors, trace_id)`: Logs SQLGlot AST validation decisions.
  - `log_repair(attempt, max_attempts, errors, trace_id)`: Logs bounded SQL validation repair attempts (`repair_attempt=1/2/...`).
  - `log_safety(operation, target_table, pre_read_count, dependent_count, risk, is_safe, blockers, trace_id)`: Logs pre-write verification and blocker detections.
  - `log_database(conn_id, operation, target_table, rows_affected, duration_ms, status, error, trace_id)`: Logs database queries.
  - `log_raw_execution(connection_id, row_count, columns, raw_rows, trace_id)`: Logs raw execution output returned directly by connector before normalization.
  - `log_normalized_result(connection_id, row_count, columns, rows, trace_id)`: Logs normalized JSON-safe / LLM-safe execution result.
  - `log_response_error(error_type, message, fallback_used, trace_id)`: Logs LLM response generation failure separately from database or tool errors.
  - `log_verification(operation, expected, actual, verified, status, error, trace_id)`: Logs post-execution state verification.
  - `log_confirmation(approval_id, decision, trace_id)`: Logs user confirmation and cancellation decisions.
  - `log_retry(node, attempt, max_attempts, reason, trace_id)`: Logs transient error retries.
  - `log_error(node, error_type, message, trace_id)`: Logs execution failures.
  - `log_status(status, duration_ms, trace_id, **details)`: Logs final lifecycle completion status.
  - `add_listener(fn)`: Registers external listeners or OpenTelemetry exporters.
- **Context Variable `current_trace_id`**: Context-local correlation ID propagating across async and sync framework boundaries.

### `app/agent/prompts.py`
Centralized LLM prompt templates:
- `SYSTEM_PROMPT`: Base persona, executive business partner guidelines, conversational tone rules, anti-robotic header prohibitions, autonomous ID management.
- `INTENT_PROMPT`: JSON classification prompt for user intent and ambiguity identification.
- `SQL_GENERATION_PROMPT`: Business goal translation rules (Performance, Growth, High-Value, Underperformance, Health Checks, Additions) strictly conforming to provided schema.
- `RESPONSE_PROMPT`: Natural language response synthesis from SQL execution outputs:
  - **Natural & Human Tone**: Conversational flow without template section headers.
  - **Dynamic Length**: Concise answers for simple questions; strategic breakdowns for complex analysis.
  - **Business-First Perspective**: Real-world business entities instead of technical database jargon.
  - **Strict Factuality & Error Reporting (Rule 6)**: Strictly forbids inventing or speculating technical errors (e.g. "technical hiccup" or "date formatting issue") unless that exact error explicitly appears in the Result data.
- `APPROVAL_PROMPT`: Polite, clear confirmation generator for safety-gated operations.
- `VALIDATION_FINDINGS_PROMPT`: Explains pre-write safety blockers conversationally.
- `CLARIFICATION_PROMPT`: Ambiguity resolution question generator.

---

## 3. Autonomous Analytics & Visualization Subsystem

Located in `app/analytics/`. Engineered to provide dynamic, evidence-driven analytical modeling and loosely coupled visualization contracts without creating rigid, hard-coded agent workflows for each individual chart type.

### `app/analytics/schemas.py`
Defines the canonical `analytics.v1` visualization and analysis contracts:
- **Enums**:
  - `AnalyticsStatus`: `SUCCESS`, `PARTIAL`, `ERROR`, `NO_DATA`.
  - `ChartType`: Standard visualization types: `BAR`, `HORIZONTAL_BAR`, `LINE`, `STEPPED_LINE`, `AREA`, `STACKED_AREA`, `PIE`, `DONUT`, `SCATTER`, `BUBBLE`, `HISTOGRAM`, `HEATMAP`, `FUNNEL`, `COMBO`, `TIME_SERIES`, `GEO_MAP`.
  - `EncodingDataType`: `QUANTITATIVE`, `TEMPORAL`, `NOMINAL`, `ORDINAL`, `GEO`.
  - `InsightSeverity`: `POSITIVE`, `WARNING`, `CRITICAL`, `INFO`.
- **Artifact Specifications**:
  - `KPIArtifact`: Executive metric card (`title`, `value`, `unit`, `target`, `delta: KPIDelta`).
  - `ChartArtifact`: Full visualization contract (`title`, `chart_type`, `dimensions`, `measures`, `x_axis`, `y_axis`, `y2_axis`, `series: list[SeriesSpec]`, `data`, `formatting: FormattingSpec`, `interactions: InteractionSpec`, `provenance: ProvenanceSpec`, `insights`).
  - `ForecastArtifact`: Predictive projection (`horizon`, `confidence_level`, `model_method`, `series: list[DataPoint]`, `training_period`, `is_estimate = True`).
  - `AnomalyArtifact`: Outlier detection (`measure`, `anomaly_count`, `anomalous_points: list[AnomalyPoint]`).
  - `TableArtifact`: Formatted tabular breakdown with conditional formatting (`columns`, `rows`, `conditional_formats: list[ConditionalFormatRule]`).
- **Traceable Insight Evidence**:
  - `InsightPayload`: Plain-language executive findings (`text`, `severity`, `confidence`, `evidence: InsightEvidence`).
  - `InsightEvidence`: Strict mathematical provenance linking assertions to source columns, dimensions, aggregated values, and underlying sample size.
- **Root Envelope**:
  - `AnalyticsResult`: Standardized exchange model (`schema_version = "analytics.v1"`, `status`, `dataset: DatasetPayload`, `artifacts`, `insights`, `metadata: AnalyticsMetadata`). Includes `.to_sanitized_dict()` producing clean, JSON-serializable payloads.

### `app/analytics/profiler.py`
Semantic inference engine deriving dimensional structures from raw query records:
- **Class `DataProfile`**:
  - Properties: `columns`, `row_count`, `dtypes`, `measures`, `temporal_dimensions`, `categorical_dimensions`, `cardinality`, `null_ratios`, `has_time_dimension`, `has_numeric_measure`, `has_multiple_measures`, `is_single_metric`.
- **Class `DataProfiler`**:
  - `profile(columns, rows) -> DataProfile`: Inspects row data types and semantic patterns (e.g., date formats, timestamps, currency tokens, unique counts) to classify numeric measures vs nominal categories vs temporal axes.

### `app/analytics/engine.py`
Deterministic computational engine calculating statistical metrics, forecasts, and evidence:
- **Class `AnalyticsEngine`**:
  - `compute_descriptive_stats(rows, measure) -> dict`: Computes count, sum, mean, median, min, max, std_dev, variance, Q1, Q3, IQR, and generates dynamic histogram bins.
  - `compute_time_series_trend(rows, time_col, measure_col) -> dict`: Calculates first/last period values, absolute delta, percentage change, and trend direction (`up`, `down`, `flat`).
  - `forecast_time_series(rows, time_col, measure_col, horizon=2, confidence_level=0.95) -> list[DataPoint]`: Implements Holt-Winters linear trend forecasting with 95% confidence intervals, returning chronological points tagged as `historical` or `predicted`.
  - `detect_anomalies(rows, measure_col, z_threshold=2.5) -> list[dict]`: Detects statistical outliers using combined Z-score and interquartile range (IQR) fences with diagnostic rationale.
  - `compute_correlation(rows, col_x, col_y) -> dict`: Computes Pearson correlation coefficient (`r`), sample size, and strength descriptor (`strong`, `moderate`, `weak`).
  - `aggregate_dataset(rows, cat_col, measure_col, method="sum") -> tuple[list[dict], dict[str, list[dict]]]`: Deterministically groups records by dimension, preserving underlying row mappings for drill-down inspection.
  - `extract_evidence(metric, rows, dimension=None) -> InsightEvidence`: Constructs traceable mathematical proof tied to verified database records.

### `app/analytics/selector.py`
Intelligent visualization selection engine constructing complete, loosely coupled visualization specifications:
- **Class `VisualizationSelector`**:
  - `should_visualize(goal, profile) -> bool`: Deterministic gating logic determining whether visual charts are warranted or if concise text is superior.
  - `select_visualization(goal, profile, rows) -> ChartArtifact | TableArtifact | None`:
    - **Single-Record Suppression**: Immediately returns `None` when `len(rows) <= 1`.
    - Automatically chooses optimal visual structures based on data characteristics and inquiry intent:
      - Funnel charts for pipeline stages (`stage`, `step`, `funnel`).
      - Geo Map visualizations for location entities (`country`, `state`, `region`).
      - Heatmaps for multi-dimensional category grids.
      - Dual-axis Combo charts for comparing heterogeneous measures (e.g. headcount vs payroll cost).
      - Bubble charts for 3-metric distributions.
      - Time Series with brush and zoom interactions for dense temporal sequences (> 12 periods).
      - Horizontal Bar charts for long category labels.
      - Donut charts for small category compositions (<= 6 slices).
      - Grouped Bar and Area charts for category vs metric comparisons.
    - **Curated Executive Color Themes (`_infer_color_theme`)**:
      - `royal_violet`: Predictive, AI, forecasts, projections, trends.
      - `emerald_growth`: Revenue, profits, margins, positive financial metrics.
      - `amber_executive`: Cost, expenses, risks, defects, churn.
      - `oceanic_cyan`: Operations, geography, traffic, sessions, nodes.
      - `slate_steel`: Distributions, histograms, benchmarks, scatter plots.
      - `corporate_indigo`: Default executive palette.
    - **Full-Precision Execution**: Calculations occur at full precision before presentation formatting.

### `app/analytics/validator.py`
Strict schema enforcement, sanity bounds, and provenance verification:
- **Class `AnalyticsValidator`**:
  - `validate_and_sanitize(result: AnalyticsResult) -> ValidationOutcome`:
    - Verifies canonical schema compliance against `analytics.v1`.
    - Enforces finite numbers (converts `NaN`, `Inf`, `-Inf` to safe nulls).
    - Verifies non-empty artifacts and valid forecast horizon parameters.
    - Strips unsupported visual properties defensively without failing valid pipeline runs.

---

## 4. Tools & Capabilities Subsystem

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

### `app/connectors/normalization.py`
Dedicated result-normalization layer ensuring all database results are converted into JSON-safe, LLM-safe representations before crossing the connector boundary into capabilities, repositories, agent nodes, or API serialization.

- **`normalize_value(val: Any) -> Any`**:
  - `datetime.date`, `datetime.datetime`, `datetime.time` → ISO-8601 string (`.isoformat()`).
  - `datetime.timedelta` → standard string representation.
  - `Decimal` → `int` if whole number (`val % 1 == 0`), `float` if fractional, `None` if NaN/Inf.
  - `uuid.UUID` → canonical string (`str(val)`).
  - `bytes`, `bytearray`, `memoryview` → decoded UTF-8 string if valid text; otherwise hex-encoded string (`\x...`).
  - `None` → `None` (`null` in JSON).
  - `dict` → recursively normalized dictionary with string keys.
  - `list`, `tuple`, `set`, `frozenset` → recursively normalized list.
  - Unknown/custom database types → `.isoformat()` if callable, or verified JSON serializable, or `str()` fallback.
- **`normalize_row(row: dict[str, Any]) -> dict[str, Any]`**: Normalizes a single database row mapping.
- **`normalize_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]`**: Normalizes an array of database records.

### `app/capabilities/comparison.py`
Database-agnostic comparison semantics layer providing cross-engine abstraction for text equality, case-folding, accent-insensitivity, pattern matching, and entity primary key resolution.

- **Enum `ComparisonSemantics(str, Enum)`**:
  - `EXACT`: Case-sensitive, accent-sensitive match.
  - `CASE_INSENSITIVE`: Case-insensitive match according to dialect collation/operators.
  - `ACCENT_INSENSITIVE`: Accent/diacritic-insensitive match.
  - `CONTAINS`: Substring search.
  - `STARTS_WITH`: Prefix search.
  - `ENDS_WITH`: Suffix search.
- **Enum `ComparisonOperator(str, Enum)`**:
  - `EQUALS`, `NOT_EQUALS`, `CONTAINS`, `STARTS_WITH`, `ENDS_WITH`, `IN`.
- **Dataclass `SemanticComparison`**:
  - Encapsulates comparison intent: `column`, `operator`, `value`, `comparison_semantics`, `collation`, `entity_pk`. Includes `to_dict()` and `from_dict()`.
- **Class `DialectComparisonCompiler`**:
  - Compiles `SemanticComparison` into dialect-specific SQL predicates across supported database engines:
    - **PostgreSQL**: `ILIKE` for case-insensitive equality; `unaccent(col) ILIKE unaccent(val)` for accent-insensitivity; standard `=` for exact.
    - **MySQL**: Standard `=` for case-insensitive (under default `_ci` collation); `COLLATE utf8mb4_bin =` for exact; `COLLATE utf8mb4_0900_ai_ci =` for accent-insensitive.
    - **SQLite**: `col = val COLLATE NOCASE` for case-insensitive; standard `=` for exact; `INSTR(col, val) > 0` for exact substring.
    - **SQL Server (T-SQL)**: `col COLLATE Latin1_General_CI_AS = val` for case-insensitive; `col COLLATE Latin1_General_CS_AS = val` for exact; `col COLLATE Latin1_General_CI_AI = val` for accent-insensitive.
    - **Oracle**: `NLSSORT(col, 'NLS_SORT = BINARY_CI') = NLSSORT(val, ...)` for case-insensitive; `NLSSORT(..., 'NLS_SORT = BINARY_AI')` for accent-insensitive; standard `=` for exact.
    - **Primary Key Bypass**: When `entity_pk` is provided, compiles directly to `col = <pk>` across all dialects without string comparison.
- **Function `infer_comparison_semantics(user_request, column, value, field_metadata) -> ComparisonSemantics`**:
  - Infers comparison semantics based on user intent keywords (exact case, case-sensitive, accent-insensitive, starts with, etc.) and column collation metadata, defaulting to `CASE_INSENSITIVE` for natural-language lookups.
- **Function `extract_entity_primary_key(resolved_entity) -> tuple[str, Any] | None`**:
  - Extracts stable primary key identifiers (e.g. `emp_no: 10001`, `id: d009`) from conversation-resolved entity context.
- **Function `compile_comparison(column, value, operator, semantics, dialect, collation, entity_pk) -> str`**:
  - High-level compilation helper. Also exposed natively on `DatabaseConnector.compile_comparison()` and `DatabaseCapability.compile_comparison()`.

### `app/capabilities/safety.py`
Dedicated **Read & Validate** capability executing the mandatory pre-write and state-based post-write safety verification workflow.

- **Class `MutationTarget`**
  - Represents discrete mutation operations across root queries and CTE branches:
    - `operation: str`: `"INSERT"`, `"UPDATE"`, or `"DELETE"`.
    - `table: str`: Target table name (e.g. `salaries`, `employees.department`).
    - `where_clause: str`: Filter predicate for targeting.
    - `set_clauses: dict[str, str]`: Updated column name to new literal/expression mapping.
    - `columns: list[str]`: Target column names for INSERT.
    - `values: list[list[str]]`: Matrix of inserted value expressions.
- **Function `extract_mutations(sql: str, dialect="postgres") -> list[MutationTarget]`**
  - Walks the SQLGlot AST (`find_all(exp.Update)`, `find_all(exp.Insert)`, `find_all(exp.Delete)`) across main statements and nested CTE branches (`WITH ...`).
- **Class `SafetyImpactReport`**
  - Canonical impact assessment report returned before permitting modifications:
    - `affected_records: list[dict[str, Any]]`: Pre-read rows matching the query criteria.
    - `affected_count: int`: Number of target rows identified in the database across all modifying operations.
    - `dependent_records: dict[str, int]`: Counts of child rows in dependent tables referencing target records.
    - `constraints: list[str]`: Active foreign keys, unique constraints, and schema rules.
    - `potential_side_effects: list[str]`: Cascade risks, orphaned data risks, multi-branch mutation warnings, or performance warnings.
    - `validation_errors: list[str]`: Blocker issues (e.g., 0 records found, missing WHERE clause, foreign key violations, conflicting CTE mutation targets).
    - `risk_assessment: str`: `"safe"`, `"moderate"`, `"high"`, or `"blocked"`.
    - `is_safe_to_proceed: bool`: Set to `False` if any blocking condition exists.
    - `has_overlapping_mutations: bool`: Flag indicating whether multiple modifying CTE branches target the same physical row(s) or have unproven overlap status.
    - `overlapping_mutation_details: list[dict[str, Any]]`: Structured diagnostics of conflicting operations, target tables, overlapping counts, and WHERE predicates.
    - `overlap_status: str`: Tri-state classification from `OverlapStatus`:
      - `NONE`: No concurrent mutations on the same target table.
      - `CONFIRMED_OVERLAP`: Statically identical criteria or dynamically confirmed intersection (`overlap_count > 0`). Modifying the same row multiple times in one statement fails in PostgreSQL; blocked if `reject_overlapping_mutations=True`.
      - `PROVABLY_DISJOINT`: Statically proven disjoint by AST satisfiability (e.g., mutually exclusive constants `emp_no = 1` vs `emp_no = 2`, disjoint `IN` sets, contradictory nullability, or opposite numeric/date ranges). Guaranteed collision-free across all database states without needing dynamic queries.
      - `UNKNOWN`: Syntactically distinct predicates that cannot be statically proven disjoint (e.g., subqueries, functions, complex expressions, nullable column interactions, or `UPDATE ... FROM` joins). Observing `overlap_count == 0` in the current database snapshot does NOT guarantee disjointness across states. Requires explicit human confirmation with `risk_assessment = "high"`, or halts execution when `block_unknown_overlap=True`.
    - `overlap_reason: str`: Diagnostic rationale for the assigned overlap status.
- **Class `ReadAndValidateCapability`**
  - `__init__(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=False)`
  - **`extract_mutations(sql: str) -> list[MutationTarget]`**: Capability-level wrapper for AST mutation extraction.
  - **`prove_predicates_disjoint(w1: str, w2: str) -> tuple[bool, str]`**: Evaluates AST boolean satisfiability across DNF disjuncts, conjuncts, alias-invariant column comparisons, literal sets, and nullability constraints.
  - **`analyze_and_read(connector, connection_id, sql, schema=None, reject_overlapping_mutations=None, block_unknown_overlap=None) -> SafetyImpactReport`**:
    - Discovers all modifying mutations across root statements and CTEs.
    - **Read Before Write**: Executes `SELECT count(*)` and pre-read `SELECT` on the live database for each target table to confirm rows exist.
    - **Dependency & Impact Analysis**: Inspects schema foreign keys pointing to each target table; if `DELETE`, inspects child tables (`IN (pk_keys)`) to detect blocking foreign-key constraints.
    - **Tri-State CTE Overlap Classification**:
      1. **Static Equality / Unconstrained**: Identical predicates or missing WHERE clauses immediately yield `CONFIRMED_OVERLAP` (blocked).
      2. **AST Disjointness Prover**: Checks if AST satisfiability proves predicates disjoint. If disjoint, yields `PROVABLY_DISJOINT`.
      3. **Dynamic Snapshot Pre-Read**: If not provably disjoint, executes dynamic intersection query `SELECT count(*) AS overlap_count FROM <table> WHERE (<p1>) AND (<p2>)`:
         - If `overlap_count > 0`: Yields `CONFIRMED_OVERLAP` (blocked when `reject_overlapping_mutations=True`).
         - If `overlap_count == 0` or query fails: Yields `UNKNOWN`. Never assumes safety from a zero-row snapshot. Escalates risk to `high` requiring confirmation, or blocks execution if `block_unknown_overlap=True`.
    - Flags blockers (`0` records found, missing `WHERE` clause, child row references, or confirmed/unknown overlapping CTE mutations) and sets `is_safe_to_proceed = False`.
  - **`verify_execution(connector, sql, pre_report=None, execution_result=None) -> dict[str, Any]`**:
    - **State-Based Verification**: For every mutation, derives affected entity keys and targeted verification conditions:
      - **UPDATE**: Executes `SELECT count(*) FROM <table> WHERE <retained_keys> AND <set_conditions>` confirming updated values exist in live database state. Preserves PostgreSQL `FROM` and `JOIN` clauses.
      - **INSERT**: Executes `SELECT count(*) FROM <table> WHERE <inserted_col_values>` confirming newly inserted records exist. For `INSERT ... SELECT`, inspects literal projections or inherited CTE filters while safeguarding against unconstrained table scans.
      - **DELETE**: Executes `SELECT count(*) FROM <table> WHERE <where_clause>` asserting remaining count equals 0.
    - **Multi-Table CTE Aggregation & Branch Identity**: Eliminates PostgreSQL driver `rowcount` truncation (where outer statement rowcount masks inner CTE mutations) by summing verified records across all modified tables while indexing per-branch results (`salaries (update #1)`, `salaries (insert #2)`).
    - Returns structured diagnostic reporting including `verified_tables` breakdown and error diagnoses.

### `app/capabilities/database.py`
High-level execution operations decoupled from agent framework.

- **Class `DatabaseCapability`**
  - `__init__(execution_repo, query_timeout=30, max_result_rows=1000, require_confirmation=True)`
  - **`execute_query(connector, connection_id, sql, user_request=None, confirmed=False) -> dict[str, Any]`**:
    - Creates an execution audit record in platform storage.
    - Executes SQL via `connector.execute(sql, timeout, max_rows)`.
    - **Success Isolation**: Wraps `self._repo.complete()` in protected error handling so repository audit serialization issues never fail a successful SQL execution.
    - Returns structured dictionary: `execution_id`, `status`, `columns`, `rows` (normalized), `raw_rows` (unnormalized), `row_count`, `rows_affected`, `has_more`, `pagination`, `duration_ms`, `error`.
  - **`execute_with_verification(connector, connection_id, sql, user_request=None, verification_sql=None) -> dict[str, Any]`**:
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
  - **Class `QueryResult`**:
    - Dataclass with `columns`, `rows`, `raw_rows`, `row_count`, `rows_affected`, `duration_ms`, `error`.
    - **`__post_init__()`**: Automatically copies `rows` into `raw_rows` if unset, and normalizes `rows` via `normalize_rows()` so results leaving any connector are guaranteed JSON-safe and LLM-safe.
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
    - Executes SQL, extracts row mapping, runs `normalize_rows(raw_rows)`, and returns `QueryResult` containing both `rows` and `raw_rows`.
    - Introspects `information_schema` and `pg_catalog` across namespaces for tables, columns, indexes, and foreign keys.
    - Normalizes PostgreSQL native types into canonical `FieldType`.

---

## 5. Guardrails, Safety & Policy Subsystem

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
  - **`assess(intent: str, *, estimated_rows: int | None = None) -> tuple[Risk, bool, str]`**:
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
  - `__init__(dialect="postgres", reject_overlapping_mutations=True)`
  - **`validate(sql: str, schema: DatabaseSchema | None = None, allow_multiple_statements=False, max_result_rows=1000, reject_overlapping_mutations=None) -> ValidationResult`**:
    - Parses SQL AST using `sqlglot.parse`.
    - Pre-parse rejects procedural PL/pgSQL `DO $$` blocks and non-CRUD commands.
    - Rejects multiple statements to prevent stacked query injection attacks.
    - Classifies statement type (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `CTE`, `OTHER`), correctly identifying modifying CTE operations.
    - Extracts referenced tables while filtering out internal CTE aliases to avoid false unknown table errors.
    - Verifies referenced tables exist in `DatabaseSchema`.
    - Blocks all DDL (`DROP`, `ALTER`, `TRUNCATE`).
    - Detects `DELETE` or `UPDATE` statements lacking a `WHERE` clause (both root statements and nested CTE branches) and flags `requires_confirmation = True`.
    - **Static CTE Overlap Detection**: Inspects concurrent modifying statements (`UPDATE`, `DELETE`) on the same table with identical or unconstrained WHERE predicates; rejects them (`valid = False`) to feed into the repair loop or requires confirmation if rejection is disabled.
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

## 6. Evaluation, Testing & Verification Subsystem

### Active Test & Eval Suite
The project maintains a 100% passing test suite (**218 passed across 28 test suites**) in `tests/` verifying agent capabilities, guardrails, normalization, token tracking, safety workflows, and autonomous analytics:

| Test File | Tests | Focus & Scenarios Evaluated |
|---|---|---|
| `tests/test_analytics_schemas.py` | 7 | Evaluates canonical `analytics.v1` schemas: serialization, KPIArtifact, ChartArtifact, ForecastArtifact, TableArtifact, AnomalyArtifact, and InsightEvidence. |
| `tests/test_analytics_profiler_and_selection.py` | 4 | Evaluates semantic data profiling: temporal/numeric inference, single metric detection, and autonomous capability matching. |
| `tests/test_analytics_engine.py` | 7 | Evaluates deterministic algorithms: descriptive stats, histograms, time series trend calculation, Holt-Winters forecasting, Z-score/IQR anomaly detection, and Pearson correlation. |
| `tests/test_analytics_selector.py` | 9 | Evaluates visualization selection: gating logic, funnels, geo maps, heatmaps, combo charts, bubble charts, brush/zoom dense time series, donut charts, and horizontal bars. |
| `tests/test_analytics_validator.py` | 4 | Evaluates strict canonical contract validation: finite bounds checks (NaN/Inf sanitization), positive horizon enforcement, and safe fallback. |
| `tests/test_analytics_color_themes.py` | 8 | Evaluates executive color theme inference across 6 curated palettes (Royal Violet, Emerald Growth, Amber Executive, Oceanic Cyan, Slate Steel, Corporate Indigo). |
| `tests/test_analytics_provenance.py` | 6 | Evaluates mathematical provenance tracking: deterministic aggregation methods, traceable evidence extraction, and underlying record group breakdown. |
| `tests/test_analytics_end_to_end.py` | 10 | Evaluates canonical end-to-end analytical scenarios: single-record/single-row analytics suppression, salary distribution histograms, 10-year salary trends, correlation analysis, predictive forecasting, complete compensation dashboard, graceful table degradation, multi-row database persistence, generic visualization selector pipeline, and intent-gated visual generation. |
| `tests/test_comparison_semantics.py` | 11 | Evaluates cross-dialect comparison compilation across PostgreSQL, MySQL, SQLite, T-SQL, and Oracle, case/accent insensitivity, and primary key bypass. |
| `tests/test_cte_overlap_tristate.py` | 17 | Evaluates AST boolean satisfiability, DNF disjuncts, literal sets, dynamic intersection pre-read, and tri-state overlap gating (`NONE`, `PROVABLY_DISJOINT`, `CONFIRMED_OVERLAP`, `UNKNOWN`). |
| `tests/test_e2e_overlap_approval.py` | 9 | Evaluates end-to-end multi-branch CTE mutation safety, human-in-the-loop approval gating, and state-based execution verification. |
| `tests/test_result_normalization.py` | 12 | Verifies result normalization across DATE, TIMESTAMP, TIMESTAMPTZ, NUMERIC/DECIMAL, UUID, BYTES, and NULL; multi-record employment history; execution success isolation from repo logging; error separation (`tool_error` vs `llm_error`); verified result markdown fallback on LLM failure. |
| `tests/test_validator.py` | 22 | Evaluates SQL safety guardrails: valid SELECT/INSERT/UPDATE/DELETE, unconstrained UPDATE/DELETE without WHERE, unknown tables, multiple statements, DDL blocking (DROP), JOIN table extraction, pre-parse rejection of procedural PL/pgSQL `DO $$` blocks, non-CRUD/command rejection, CTE alias filtering, static CTE identical-target rejection, and approval mode. |
| `tests/test_validation_repair.py` | 4 | Evaluates bounded SQL validation repair loop: repair attempt prompt feedback injection, procedural `DO $$` repair to declarative CTE execution, bounded retry termination (`max_repair_attempts=2`), structured `[REPAIR]` logging, and cross-turn/session state isolation. |
| `tests/test_safety_workflow.py` | 22 | Evaluates mandatory Read Before Write, child dependency detection, blocking cascade risks, single-turn approval execution, state-based UPDATE verification, multi-table CTE INSERT/UPDATE state verification, live driver rowcount truncation aggregation, partial failure detection, same-table multi-branch CTE collision resolution, UPDATE with FROM/JOIN preservation, INSERT SELECT table-scan safeguards, dynamic CTE intersection overlap detection/rejection, disjoint CTE approval gating, and end-to-end graph blockers. |
| `tests/test_token_usage.py` | 5 | Evaluates token tracking across individual model calls, single-turn interactions, and cumulative conversation storage in SQLite. |
| `tests/test_business_context.py` | 5 | Evaluates business semantics extraction: domain classification (workforce, ecommerce), business entity mapping, KPI inference, and dynamic quick prompts. |
| `tests/test_observability.py` | 6 | Evaluates `AgentObserver`: structured terminal output, trace correlation, tool logging, raw execution logging, and OpenTelemetry record formatting. |
| `tests/test_autonomous_interaction_flow.py` | 3 | Evaluates end-to-end conversation flow, natural language synthesis, and approval resolution. |
| `tests/test_autonomous_runtime.py` | 5 | Tests deterministic goal assessment, route selection (`DELETE` → `APPROVAL`, simple read → `DIRECT`), capability context selection without discovery, and policy enforcement. |
| `tests/test_conversations.py` | 10 | Evaluates conversation persistence, chronological message ordering, analytics_json round-trip restoration, natural confirmation parsing, recent dialogue formatting, conversation-aware intent/tool selection, anaphora/entity continuation resolution, and unified runtime/graph intent agreement. |
| `tests/test_llm.py` | 10 | Evaluates vendor-neutral LLM providers, multi-model settings resolution (DECISION_MODEL, LLM_MODEL, SMALLER_LLM_MODEL), role-based ModelRegistry mappings, services multi-model creation, and node model delegation. |
| `tests/test_postgres_connection.py` | 1 | Tests PostgreSQL connector initialization and statement timeout handling. |
| `tests/test_schema_models.py` | 4 | Evaluates canonical schema models: defaults, field normalization, entity structures, and full schema serialization. |
| `tests/test_storage.py` | 8 | Evaluates metadata repository operations: CRUD for connections, schema versions, execution audit logging, and safe JSON serialization. |
| `tests/test_database_knowledge.py` | 2 | Evaluates World 2 knowledge store: authoritative schema graph publishing, search indexing, and fact/inference separation. |
| `tests/test_formatter.py` | 7 | Evaluates prompt compaction: validates schema serialization into concise LLM context, including primary keys, descriptions, foreign keys, and business semantics. |

### Runtime Verification Mechanisms
- **SQL Validation Guardrail**: `AgentNodes.validate_sql` acts as pre-execution verification.
- **Pre-Write Impact Assessment**: `ReadAndValidateCapability.analyze_and_read` asserts record existence and dependent records before modification.
- **Post-Execution Verification**: `ReadAndValidateCapability.verify_execution` asserts rows affected match pre-read expectations.
- **Verified Fallback Rendering**: `format_verified_result` ensures verified database records are delivered even if LLM response generation fails.
- **Auditing & Traceability**: `ExecutionRepository.create` and `complete` track status, rows affected, query duration, generated SQL, and error traces.

### Evaluation Benchmark Plan
As documented in `implementation_plan.md` (Phase 19), the next phase includes an automated evaluation benchmark:
- Benchmark corpus: 100–500 natural language database tasks with expected outcomes.
- Evaluated metrics: Intent classification accuracy, routing correctness, SQL correctness, SQL safety compliance, plan quality, repair attempt success rate, token consumption, and execution latency.

---

## 7. Knowledge & Database Intelligence Subsystem

Located in `app/knowledge/` and `app/schema/`.

### `app/knowledge/business_semantics.py`
Business-oriented understanding and domain semantics engine. Analyzes database schemas and operational data to build a business-level model of the organization.

- **Models**:
  - `BusinessEntitySemantics(table_name, business_term, description, role, key_metrics)`
  - `BusinessContext(domain, domain_key, summary, entities, processes, kpis, quick_prompts)`
- **`analyze_business_semantics(schema: DatabaseSchema) -> BusinessContext`**:
  - Inters business domain (`workforce`, `ecommerce`, `saas`, `finance`, `healthcare`, `education`, `operations`).
  - Maps database tables into real-world business concepts (e.g. `employee` → Staff Directory, `department` → Business Units).
  - Infers core business processes (e.g. Talent Acquisition, Compensation Reviews, Department Staffing).
  - Infers Key Performance Indicators (e.g. Total Headcount, Fastest-Growing Units, Average Compensation).
  - Generates context-aware, executive quick prompts tailored to the company's domain.

### `app/knowledge/service.py`
Read-only query service for the agent's database world model. Chat requests query this service; they never trigger live database discovery.

- **Class `DatabaseKnowledgeService`**
  - **`get_database_profile(connection_id: str) -> dict[str, Any] | None`**: Returns DB engine, version, driver, capabilities, and business context.
  - **`get_table(connection_id: str, table_name: str) -> dict[str, Any] | None`**: Returns table metadata and columns.
  - **`search_tables(connection_id: str, query: str) -> list[dict[str, Any]]`**: Deterministic keyword search across tables and descriptions.
  - **`search_columns(connection_id: str, query: str) -> list[dict[str, Any]]`**: Finds columns matching search terms.
  - **`get_relationships(connection_id: str, table_name: str) -> list[dict[str, str]]`**: Retrieves foreign key graph edges for a table.
  - **`get_related_tables(connection_id: str, table_name: str) -> list[str]`**: Finds all neighboring tables in the relational graph.
  - **`get_business_context(connection_id: str) -> dict[str, Any]`**: Retrieves cached or computed business understanding for the connection.
  - **`get_quick_prompts(connection_id: str) -> list[str]`**: Returns dynamic business quick prompts.
  - **`get_relevant_schema(connection_id: str, goal: str) -> str`**: Formats stored schema context relevant to goal, enriched with business domain semantics.
  - **`get_database_capabilities(connection_id: str) -> list[str]`**: Returns supported SQL features (SELECT, INSERT, UPDATE, DELETE, transactions).

### `app/knowledge/sync.py`
Target database synchronization pipeline.

- **`schema_fingerprint(schema: DatabaseSchema) -> str`**: Generates a SHA-256 hash of canonical schema metadata to detect schema drift.
- **Class `DatabaseSyncService`**:
  - **`sync(connector, connection_id, sync_type="fast") -> dict[str, Any]`**: Runs discovery, computes fingerprint, updates database profile, extracts business semantics, atomically replaces graph projection, runs heuristic inferences on `deep` sync, and logs audit record.
  - **`_make_profile(schema, fingerprint) -> dict[str, Any]`**: Constructs standardized database profile.
  - **`_store_safe_inferences(connection_id, schema) -> None`**: Generates explainable semantic inferences stored strictly in `database_inferences`.

### `app/schema/discovery/engine.py`
- **Class `SchemaDiscoveryEngine`**:
  - `discover_and_store(connector, connection_id) -> DatabaseSchema`: Invokes connector discovery, validates non-empty entity list, and saves versioned snapshot in `SchemaRepository`.
  - `get_schema(connection_id) -> DatabaseSchema`: Retrieves latest validated schema snapshot.

### `app/schema/models.py`
Pydantic canonical models decoupling engine-specific details:
- `FieldType(str, Enum)`: Normalized types (`STRING`, `INTEGER`, `DECIMAL`, `BOOLEAN`, `JSON`, `UUID`, `DATE`, `DATETIME`, etc.).
- `FieldSchema`: Column name, native type, normalized type, nullable, primary key, allowed values.
- `IndexSchema`: Index name, columns, uniqueness.
- `RelationshipSchema`: Foreign key edge (`from_entity`, `from_field`, `to_entity`, `to_field`, `relationship_type`).
- `EntitySchema`: Table or view definition with fields, indexes, and relationships.
- `DatabaseSchema`: Full database representation with namespaces, entities, relationships, and metadata.

### Schema Formatting & Retrieval
- **`app/schema/formatter.py`**:
  - `format_schema_for_llm(schema: DatabaseSchema, business_context=None) -> str`: Compresses full schema into concise markdown format for LLM context windows, incorporating business concepts, processes, and KPIs.
- **`app/schema/retrieval.py`**:
  - `SchemaRetriever.retrieve(schema, user_request, business_context=None) -> str`: Selects relevant schema components and business semantics for given requests.

---

## 8. Storage, Conversation & Persistence Subsystem

Located in `app/storage/` and `app/conversation.py`.

### `app/conversation.py`
Manages conversation continuity, durable context summarization, analytical state persistence, and human approval parsing.

- **Class `ConversationService`**:
  - `begin(connection_id: str, conversation_id: str | None) -> ConversationModel`: Retrieves existing connection-scoped conversation or creates a new one.
  - `record_user(conversation_id: str, message: str) -> None`: Appends user message to history.
  - `get_recent_history(conversation_id: str, exclude_last: bool = True, max_messages: int = 6) -> list[dict[str, str]]`: Retrieves chronological recent dialogue turns.
  - `format_recent_dialogue(conversation_id: str, exclude_last: bool = True, max_messages: int = 6) -> str`: Formats previous turns (`User: ...`, `Assistant: ...`) for prompt injection.
  - `build_context_string(summary: str | None, dialogue: str) -> str`: Combines high-level summary and recent dialogue into coherent multi-turn context.
  - `complete_turn(conversation: ConversationModel, user_message: str, assistant_response: str, analytics_result: dict[str, Any] | None = None) -> str`: Appends assistant message, serializes `analytics_result` as JSON into `MessageModel.analytics_json`, updates in-memory and persisted summary via LLM (`SUMMARY_PROMPT`), and records token usage.
  - `confirmation_decision(message: str) -> str | None`: Recognizes affirmative ("yes", "confirm", "proceed", "sure") and negative ("no", "cancel", "stop", "abort") confirmation phrasing.

### `app/storage/models.py`
SQLAlchemy ORM models for SQLite (`platform.db`):
- `ConnectionModel`: Registered database connection metadata (no passwords).
- `SchemaModel`: Discovered versioned schema snapshots (`schema_json`).
- `ExecutionModel`: History of executed queries, status, duration, affected rows, results JSON, errors.
- `DatabaseProfileModel`: Discovered DB identity, server versions, fingerprint, capabilities, business context features.
- `DatabaseSyncRunModel`: Audit trail for fast/deep sync runs and entity counts.
- `DatabaseEntityModel`: Searchable table projection for fast local lookup.
- `DatabaseRelationshipModel`: Foreign key graph edges for join exploration.
- `DatabaseInferenceModel`: AI-derived semantic tags and heuristics (strictly separated from facts).
- `ConversationModel`: Multi-turn conversation sessions with cumulative token metrics (`total_input_tokens`, `total_output_tokens`, `total_tokens`) and summary.
- `MessageModel`: Chronological messages (`user` or `assistant`), including `analytics_json: str | None` column persisting validated analytical results across turns.
- `ApprovalModel`: Human approval holds with proposed SQL and resolution status (`pending`, `approved`, `cancelled`, `failed`).
- `AnalyticsModel`: Durable analytical execution snapshots (`conversation_id`, `connection_id`, `execution_id`, `user_request`, `status`, `schema_version`, `analytics_json`, `created_at`).
- `init_db(db_path: str) -> sessionmaker[Session]`: Initializes database tables and returns SQLite session factory.

### `app/storage/repositories.py`
Clean repository pattern abstracting SQLite transactions:
- **`ConnectionRepository`**: `create`, `get`, `list_all`, `update`, `update_status`, `delete`.
- **`SchemaRepository`**: `save` (auto-increments version), `get_latest`, `get_by_id`, `update_schema_json`.
- **`ExecutionRepository`**:
  - `create(...) -> ExecutionModel`
  - `complete(execution_id, status, rows_affected, result_json, duration_ms, error) -> ExecutionModel`: Safely serializes `result_json` using `json.dumps(..., default=str)` with fallback, preventing serialization crashes from breaking execution audits.
  - `get(execution_id) -> ExecutionModel`
  - `list_by_connection(connection_id, limit=50) -> Sequence[ExecutionModel]`
- **`DatabaseKnowledgeRepository`**: `get_profile`, `upsert_profile`, `start_sync`, `finish_sync`, `replace_authoritative_graph`, `list_entities`, `list_relationships`, `add_inference`.
- **`ConversationRepository`**: `create`, `get`, `list_by_connection`, `add_message`, `get_messages`, `update_summary`, `add_token_usage`.
- **`ApprovalRepository`**: `create`, `get`, `get_pending`, `get_latest_pending_for_connection`, `resolve`, `list_by_connection`.
- **`AnalyticsRepository`**: `create(connection_id, conversation_id, execution_id, user_request, status, schema_version, analytics_json)`, `get(id)`, `list_by_conversation(conversation_id)`, `list_by_connection(connection_id)`, `delete_by_conversation(conversation_id)`.

---

## 9. LLM Provider Subsystem

Located in `app/llm/`. Decoupled multi-model architecture enabling heterogeneous model orchestration across different cognitive tasks.

### Multi-Model Role Architecture
Rather than relying on a single monolithic model, the agent separates cognitive responsibilities across specialized models:
- **`DECISION_MODEL` (`services.decision_llm`)**: Specialized for intent classification, capability and tool selection, and deterministic routing. (e.g. `gemini-2.5-flash`, `gemini-3.5-flash-lite`).
- **`LLM_MODEL` (`services.llm`)**: Primary reasoning engine for complex SQL generation, schema relationship synthesis, validation repair, and natural-language response generation.
- **`SMALLER_LLM_MODEL` (`services.smaller_llm`)**: Lightweight model for low-latency background tasks such as conversation summarization and memory compaction.
- **Heterogeneous Multi-Provider Support**: Different models can be hosted on different providers (e.g., Gemini for intent/tools, Groq for SQL). `settings.resolve_provider_for_model(model_name)` dynamically routes each model to its respective provider.

### `app/llm/base.py`
- **Class `LLMResponse`**: Standardized response container (`content`, `structured`, `model`, `usage`, `finish_reason`).
- **Class `LLMProvider(ABC)`**:
  - `model`: Abstract property exposing the configured model name identifier.
  - `generate(messages, temperature=None, max_tokens=None) -> LLMResponse`
  - `generate_structured(messages, response_model, temperature=None, max_tokens=None) -> LLMResponse`

### `app/llm/gemini.py`
- **Class `GeminiProvider(LLMProvider)`**:
  - Wraps official `google-genai` SDK calling Google Gemini models (e.g. `gemini-2.5-flash`, `gemini-3.5-flash-lite`).
  - Converts system messages into native `system_instruction` and user/assistant messages into `types.Content`.
  - Supports JSON schema enforcement through `response_mime_type="application/json"` and Pydantic validation via `model_validate`.
  - Implements exponential backoff retry for transient API errors (503 UNAVAILABLE, 429) and error mapping (`LLMTimeoutError`, `LLMError`).

### `app/llm/groq.py`
- **Class `GroqProvider(LLMProvider)`**:
  - Wraps official `groq` SDK calling models such as `qwen/qwen3.8-27b` or `llama-3.3-70b-versatile`.
  - Supports JSON schema enforcement through `response_format={"type": "json_object"}` and Pydantic validation via `model_validate`.
  - Implements retry and error mapping (`LLMTimeoutError`, `LLMError`).

### `app/llm/tracker.py`
- **Class `TokenTracker`**:
  - Thread/async-safe accumulator tracking token usage for all model calls during an interaction.
  - Computes `current_interaction` totals (`input_tokens`, `output_tokens`, `total_tokens`).
  - Exports standardized `InteractionTokenUsage` with `current_interaction`, `conversation_total`, and `model_calls`.
- **`active_token_tracker: ContextVar[TokenTracker | None]`**: Request-scoped context variable.
- **`record_response_tokens(response, default_model="")`**: Safe registration of token counts from `LLMResponse`, avoiding duplicate counting via `_tokens_recorded` flag.

---

## 10. Application & API Orchestration

### `app/main.py`
- **`create_app() -> FastAPI`**: Creates FastAPI application, configures CORS, and registers global `AppError` handlers.
- **`lifespan(app: FastAPI)`**: Lifecycle context manager initializing `Services` on startup and tearing down active database connections on shutdown.
- **`start()`**: CLI entry point invoked by `uv run start` running Uvicorn.

### `app/logging.py`
- **`setup_logging(level="INFO") -> None`**:
  - Configures structured, single-line console logging.
  - **Console Encoding Safety**: Automatically reconfigures `sys.stdout` encoding to UTF-8 with `errors="replace"`, preventing Windows console `charmap` UnicodeEncodeErrors on unicode characters (e.g. arrows `→`).
- **`get_logger(name: str) -> logging.Logger`**: Returns a named logger.

### `app/services.py`
- **Class `Services`**: Central dependency injection container providing singletons for repositories, capabilities, runtime engines, validators, knowledge services, connector pools, and role-based LLM providers (`llm`, `decision_llm`, `smaller_llm`).
  - `get_llm(role_or_model: str) -> LLMProvider`: Dynamically resolves provider by role (`decision`, `intent`, `tools`, `smaller`, `summary`, `sql`, `primary`) or model name.
- **`create_llm_provider(settings, model, default_provider) -> LLMProvider`**: Factory instantiating the right provider (`GeminiProvider` or `GroqProvider`) for any given model string.
- **`create_services(settings: Settings) -> Services`**: Bootstraps metadata SQLite database, role-based LLM providers (reusing instances when models match), discovery engine, validator, and autonomous runtime.

### `app/config.py`
- **Class `Settings(BaseSettings)`**: Pydantic settings loading `.env` configuration:
  - `llm_model`: Primary model for SQL generation and response synthesis (e.g. `gemini-2.5-flash`).
  - `decision_model`: Optional model for intent classification and tool selection (e.g. `gemini-3.5-flash-lite`).
  - `smaller_llm_model`: Optional model for lightweight tasks like conversation summarization.
  - `resolved_decision_model` / `resolved_smaller_llm_model`: Graceful fallback properties defaulting to `llm_model` when specific roles are unset.
  - `resolve_provider_for_model(model_name: str) -> str`: Resolves provider (`gemini` vs `groq`) per model based on naming patterns or defaults to `llm_provider`.
  - Whitespace-stripping validators (`_strip_strings`) ensuring clean parsing from `.env` keys.
- **`get_settings() -> Settings`**: Cached settings factory (`lru_cache`).

### API Routes & Schemas
Located in `app/api/`.

#### Connections API (`app/api/routes/connections.py`)
- `POST /connections`: Register connection and store password in OS keyring.
- `GET /connections`: List all registered connections.
- `GET /connections/{id}`: Get specific connection metadata.
- `PATCH /connections/{id}`: Update connection display name.
- `POST /connections/{id}/test`: Test live connectivity to target database.
- `POST /connections/{id}/discover`: Run initial schema onboarding discovery.
- `POST /connections/{id}/sync?deep=true`: Refresh local database model.
- `GET /connections/{id}/profile`: Retrieve agent database intelligence profile.
- `GET /connections/{id}/business-context`: Retrieve inferred business domain, entities, processes, and KPIs.
- `GET /connections/{id}/quick-prompts`: Retrieve context-aware executive quick prompts.
- `GET /connections/{id}/schema`: Retrieve latest discovered schema JSON translated for frontend explorer.
- `GET /connections/{id}/tables/{table_name}/data?limit=50&offset=0`: Fetch paginated live records for a specific table.
- `DELETE /connections/{id}`: Disconnect, delete credentials, and delete metadata.

#### Conversations API (`app/api/routes/conversations.py`)
- `GET /conversations?connection_id={id}&limit=50`: List past conversation sessions for a connection, newest first.
- `GET /conversations/{conversation_id}/messages`: Return all chronological messages in a conversation turn, restoring any persisted `analytics_result`.
- `GET /conversations/{conversation_id}/analytics`: Retrieve all durable analytical snapshots generated in a conversation session.

#### Interactions API (`app/api/routes/interactions.py`)
- `POST /interactions`: Main user endpoint. Assesses goal, loads stored intelligence, executes LangGraph workflow (including analytics enrichment), resolves confirmations, tracks token usage, and returns natural-language answer with generated SQL, execution stats, and canonical `analytics_result`.
  - **Separation of Errors**: Distinguishes `tool_error` (database/connector failures) from `llm_error` (model generation/token failures).
  - **Verified Result Fallback**: If LLM generation fails, verified database records and analytics insights are returned directly in the response.
  - **Analytics Integration**: Injects validated `analytics_result` at the response root and within `technical_details`, and persists to SQLite.
  - **Technical Diagnostics (`technical_details`)**: Contains `execution_id`, `sql`, `intent`, `execution_result`, `approval_id`, `approval_status`, `safety_report`, `verification_report`, `token_usage`, `analytics_result`, `error`, `tool_error`, `llm_error`, `response_generation_error`, `raw_execution_result`, and `normalized_result`.
- `GET /executions/{id}`: Fetch audit record of a past execution.
- `PATCH /schema/{schema_id}`: Enrich stored schema with domain descriptions and allowed field values.
- `POST /connections/{connection_id}/schema/import`: Import JSON schema representation directly.

---

## 11. Frontend Subsystem

Located in `frontend/`. Implements the **Agentic Database Studio**, a modern React single-page application engineered for natural, safe, and intuitive database interaction.

### Frontend Architecture & Design System
- **Core Framework**: React 18, Vite, TypeScript.
- **Styling Architecture**: Vanilla CSS design system (`frontend/src/index.css`, `frontend/src/App.css`) adhering to modern executive aesthetics:
  - Deep dark-mode color palette (`--bg-primary: #0b0f19`, `--bg-secondary: #111827`, `--accent-indigo: #6366f1`, `--accent-emerald: #10b981`).
  - Glassmorphic panels, subtle borders, custom scrollbars, and micro-transitions.
  - Zero layout shift and fully responsive data layouts.
- **Iconography**: `lucide-react`.
- **Mascot Asset Integration**: Animated **Fluffy Avatar Pack** (`/public/fluffy/`) supporting 24 distinct emotional and activity expressions in WebP, GIF, and PNG formats.

### Application Coordinator (`frontend/src/App.tsx`)
Top-level application container coordinating global state, layout splitters, and view navigation:
- **Global State**:
  - `connections`: List of registered database connections.
  - `activeConnectionId`: Currently selected database target.
  - `schema`: Discovered canonical schema representation for the active database.
  - `businessContext`: Domain understanding, business entities, processes, and KPIs.
  - `messages`: Chronological list of `ChatMessage` objects in the active session.
  - `conversationId`: Persistent UUID identifying the active multi-turn conversation.
  - `activeTab`: View selection (`chat`, `schema`, `connections`).
  - `showHistory`: Controls the visibility of the left-sidebar conversation history drawer.
  - `lastTokenUsage`: Token consumption metrics from the latest interaction.
  - `errorBanner`: Dismissible global alert banner.
- **Key Lifecycle Handlers**:
  - `loadConnections()`: Fetches database connections on boot and selects the active connection.
  - `loadSchema(connectionId)`: Loads schema snapshot or triggers auto-discovery, followed by loading domain business context and executive prompts.
  - `handleSendMessage(text)`: Posts user inquiry to `/interactions`, handles streaming loading states, tracks active `conversationId`, updates cumulative token usage, and detects pending approval hold state (`isApprovalPrompt`).
  - `handleResumeConversation(conversationId, messages)`: Reconstructs chat message history from `/conversations/{id}/messages` and switches to the active chat session.
  - `handleNewConversation()`: Resets conversation session state for clean querying without page reloads.
  - `handleConnectionsChanged(updated)`: Reactively syncs connection modifications (creation, renaming, deletion).

### API Client Layer (`frontend/src/api.ts`)
Typed HTTP client abstraction wrapping backend REST endpoints with defensive error parsing (`detail` or `message`):
- **Connection Operations**:
  - `getConnections() -> Promise<Connection[]>`
  - `createConnection(data: ConnectionCreate) -> Promise<Connection>`
  - `testConnection(connectionId) -> Promise<{ success: boolean; message: string }>`
  - `deleteConnection(connectionId) -> Promise<void>`
  - `updateConnection(connectionId, data: ConnectionUpdate) -> Promise<Connection>`
  - `reconnect(connectionId) -> Promise<{ success: boolean; message: string }>`
- **Schema & Database Operations**:
  - `discoverSchema(connectionId) -> Promise<SchemaResponse>`
  - `syncDatabase(connectionId, deep=false) -> Promise<any>`
  - `getDatabaseProfile(connectionId) -> Promise<DatabaseProfile>`
  - `getBusinessContext(connectionId) -> Promise<BusinessContext>`
  - `getQuickPrompts(connectionId) -> Promise<{ prompts: string[] }>`
  - `getSchema(connectionId) -> Promise<SchemaResponse>`
  - `getTableData(connectionId, tableName, limit=50, offset=0) -> Promise<TableDataResponse>`
- **Conversation Operations**:
  - `getConversations(connectionId, limit=50) -> Promise<ConversationSummary[]>`
  - `getConversationMessages(conversationId) -> Promise<ConversationMessage[]>`
- **Interaction Loop**:
  - `sendInteraction(payload: { connection_id, conversation_id?, message }) -> Promise<InteractionResponse>`

### TypeScript Domain Contracts (`frontend/src/types.ts` & `frontend/src/types/analytics.ts`)
Comprehensive type definitions strictly mirroring backend Pydantic models:
- **Connection Models**: `Connection`, `ConnectionCreate`, `ConnectionUpdate`.
- **Schema & Metadata Models**: `DatabaseProfile`, `SchemaTable`, `SchemaColumn`, `SchemaData`, `SchemaResponse`.
- **Token Telemetry**: `TokenUsageDetail`, `ModelCallUsage`, `InteractionTokenUsage`.
- **Execution & Safety**: `ExecutionResult`, `SafetyReport`, `VerificationReport`, `InteractionTechnicalDetails`.
- **Interaction Contract**: `InteractionResponse` (with root and technical details `analytics_result`).
- **UI State Models**: `ChatMessage` (sender, text, timestamp, token usage, technical details, `analytics_result`, approval state flags).
- **Business Semantics**: `BusinessEntitySemantics`, `BusinessContext`.
- **Conversation Persistence**: `ConversationSummary`, `ConversationMessage` (with `analytics_result`).
- **Tabular Data**: `TableDataResponse`.
- **Canonical Analytics Contract (`frontend/src/types/analytics.ts`)**:
  - `AnalyticsResult`: Root analytical response containing `status`, `dataset`, `artifacts`, `insights`, and `metadata`.
  - `DatasetPayload`: Structured schema-safe record set (`columns`, `dtypes`, `rows`, `row_count`).
  - `Artifacts`: Composable visual specifications (`KPIArtifact`, `ChartArtifact`, `ForecastArtifact`, `TableArtifact`, `AnomalyArtifact`).
  - `ChartArtifact`: Full visual grammar encoding (`chart_type`, `title`, `encoding`, `x_axis`, `y_axis`, `series`, `measures`, `formatting`, `metadata`, `is_estimate`).
  - `InsightPayload`: Actionable takeaways with `severity` (`info`, `positive`, `warning`, `critical`), metric references, and supporting data rows.
  - `Visual Encodings`: `AxisSpec`, `SeriesSpec`, `EncodingSpec`, `FormattingSpec`, `ColorTheme`, and 12+ `ChartType` variants.

### Component Ecosystem (`frontend/src/components/`)

#### `Navbar.tsx`
Sticky executive header providing persistent controls across all studio tabs:
- Database selector dropdown with live status indicator.
- Manual schema refresh trigger with animated spinner.
- Token consumption badge (`TokenBadge`) showing interaction and total tokens.
- Navigation tab switcher (`Chat`, `Schema`, `Manage Connections`).
- Fluffy agent avatar branding.

#### `ChatInterface.tsx`
Central conversational workspace combining natural dialogue with database intelligence:
- **Unified Response & Analytics Flow**: Seamlessly embeds the `AnalyticsCardContainer` directly inside the assistant message bubble (`.message-bubble-assistant`), eliminating distracting section headers (like "Analytics Artifacts") and providing a clean, continuous executive narrative.
- **Single-Record Suppression**: Enforces strict suppression of analytical views and KPI widgets when SQL query results contain a single record (`rowCount <= 1`), ensuring simple record lookups remain concise and distraction-free.
- **Clean "Assistant" Identity**: Features a simplified "Assistant" sender label and optimized typography/sizing for rapid cognitive processing.
- **Dynamic Business-Aware Quick Prompts**: Suggests high-value executive prompts inferred from active business context (workforce metrics, financial growth, customer retention, anomalies).
- **Human-in-the-Loop Confirmation**: Displays prominent approval holding cards for high-risk mutations (`UPDATE`, `DELETE`) with single-click "Proceed with Change" and "Cancel Operation" action buttons.
- **Side-by-Side Diagnostic & Result Drawers**: Collapsible `TechnicalDetailsDrawer` and `QueryResultsDrawer` positioned unobtrusively below the unified message container.
- **Conversation Management**: Slide-in drawer toggle for past session recall and instant "New Chat" session reset.

#### `ConversationHistory.tsx`
Slide-in drawer on the left side of the workspace enabling multi-turn conversation continuity:
- Lists previous chat sessions sorted newest first with summary title, date/time, and cumulative token count.
- Expandable message previews showing user questions and assistant answers.
- "Resume Conversation" button to load full historical messages into active chat state.
- "New Conversation" button to instantly start a fresh session.

#### `ConnectionManager.tsx`
Dedicated database management view providing complete control over target databases:
- Connection cards displaying database engine, host, port, database name, and status badge.
- Inline database renaming with instant persistence.
- Live connectivity testing with visual latency and success/error feedback.
- Triggers for schema re-discovery and full database synchronization.
- Safe two-step deletion flow preventing accidental removal of connection credentials.

#### `ConnectionModal.tsx`
Modal dialog for registering new PostgreSQL connections with form validation:
- Input fields: Display Name, Database Type, Host, Port, Database Name, User, Password, SSL Mode.
- Direct connectivity validation upon submission.

#### `FluffyAvatar.tsx`
Animated agent mascot system bringing emotional intelligence and real-time visual feedback:
- Supports 24 expressive states: `idle`, `talking`, `wave`, `wink`, `happy`, `thumbs_up`, `cuddle`, `celebrate`, `dance`, `thinking`, `idea`, `confused`, `cool`, `work`, `coffee_break`, `sleep`, `read`, `search`, `point`, `hello`, `shy`, `excited`, `angry`.
- **Dynamic Emotion Inference (`determineMessageFluffyState`)**:
  - Maps approval holds (`isApprovalPrompt`) to `point`.
  - Maps successful mutations (created, updated, deleted) to `thumbs_up`.
  - Maps execution or query errors to `confused`.
  - Maps analytical insights and tabular data results to `idea`.
  - Maps executive briefings to `happy`.
  - Defaults to `talking` during conversational delivery.
- Background state preloading (`preloadFluffyStates`) ensuring flicker-free transitions.

#### `SchemaInspector.tsx`
Interactive schema visualizer displaying all discovered tables, column definitions, data types, nullability, primary key indicators, and foreign key relations.

#### `TableExplorer.tsx` & `DataTable.tsx`
Interactive live data explorer:
- Table selection sidebar with schema grouping.
- High-performance tabular data grid (`DataTable`) with server-side pagination (limit/offset), column sorting, search filtering, and total record counts.

#### `TechnicalDetailsDrawer.tsx`
Slide-out diagnostics panel providing complete transparency into the agent execution pipeline:
- Executed SQL query with syntax highlighting and copy button.
- Execution duration in milliseconds and affected row metrics.
- Safety assessment report (pre-read affected count, dependent foreign key counts, cascade warnings).
- Post-write verification report.
- Token usage breakdown (prompt, completion, per-model counts).
- Isolated error diagnostics (`tool_error` vs `llm_error`).

#### `QueryResultsDrawer.tsx`
Slide-out drawer displaying full tabular result sets with responsive horizontal scrolling, column headers, and null value handling.

#### `TokenBadge.tsx`
Header badge showing per-turn token usage and conversation cumulative totals, with an interactive popover detailing prompt vs completion tokens and model breakdown.

#### `MarkdownRenderer.tsx`
GitHub-flavored markdown renderer optimized for executive readability:
- **Executive Word & Metric Highlighting**: Dynamic recursive text scanner (`highlightPlainText`) wrapping key numerical values, currencies (`$120K`), percentages/deltas (`+15.2%`, `-4.0%`), quantities/volumes (`1,450`), and operational status words (`Completed`, `Approved`, `Confirmed`, `Created`, `Deleted`, `Warning`) in styled `.hl-pill` chips for single-glance scannability.
- **Code Blocks & Syntax Formatting**: Customized code block headers with language tags, syntax highlighting, and one-click clipboard copy buttons.
- **Responsive Tables**: Clean border rendering, shaded headers, and responsive horizontal scrolling.

### Analytics & Visualization UI Ecosystem (`frontend/src/components/analytics/`)
Modular, extensible UI component ecosystem consuming canonical `analytics.v1` specifications:
- **`AnalyticsCardContainer.tsx`**: Unified presentation container rendered directly within the assistant bubble. Eliminates visual segmentation and redundant labels. Enforces strict single-record suppression (`rowCount <= 1` returns `null`). Renders a subtle CSV export button when `rowCount > 1`, followed by KPI cards, charts, forecasts, anomalies, conditional tables, and evidence-backed insights.
- **`KPIWidget.tsx`**: Executive metric cards presenting key measurements with non-technical compact formatting (`formatCompactNumber`), delta indicators (`+12.4%`, `-3.1%`), benchmark targets, and calculation metadata.
- **`ChartRenderer.tsx`**: Recharts-powered visualization powerhouse supporting 12+ distinct chart types (`bar`, `horizontal_bar`, `line`, `stepped_line`, `area`, `stacked_area`, `pie`, `donut`, `scatter`, `bubble`, `histogram`, `heatmap`, `combo`, `funnel`, `time_series`, `geo_map`):
  - **Dynamic Theme Pairing**: Automatically pairs domain-specific executive palettes via `getColorTheme` (`corporate_indigo`, `emerald_growth`, `oceanic_cyan`, `amber_warning`, `amethyst_luxury`, `slate_neutral`).
  - **Interactive Drill-Down Record Inspector**: Allows users to click on any bar, slice, scatter point, or data cell to trigger an interactive drill-down modal displaying the exact verified records (`ShieldCheck`) contributing to that visual mark.
  - **High-Precision Custom Tooltips**: Displays formatted compact units for presentation while retaining exact internal numbers on hover.
  - **Forecast Distinctions**: Automatically marks estimated/projected series with dashed strokes and estimation disclaimers.
- **`ForecastChart.tsx`**: Specialized time-series forecasting component rendering actual historical data with solid strokes and future projected intervals with dashed strokes and uncertainty envelopes.
- **`InsightCard.tsx`**: Evidence-driven insight cards with severity badging (`info`, `positive`, `warning`, `critical`). Includes an expandable "Show Underlying Evidence" drawer exposing query context and row-level proof.
- **`ConditionalTableRenderer.tsx`**: Advanced tabular reports with gradient heatmaps, numeric bar fills, and threshold alerts.
- **`HeatmapRenderer.tsx` & `FunnelRenderer.tsx` & `GeoMapRenderer.tsx`**: Specialized visualizers for multi-dimensional cross-tabulations, staged conversion funnels, and geographic coordinates.
- **`AnalyticsFallbackTable.tsx`**: Robust fallback component ensuring that if any chart fails to mount or validate, verified database records are gracefully presented in a structured table.

### Analytics Styling & Utility Foundations (`frontend/src/utils/`)
- **Executive Color Themes (`frontend/src/utils/colorThemes.ts`)**: Curated semantic palettes avoiding rainbow "candy shop" artifacts. Matches themes based on metrics (`emerald_growth` for revenue, `corporate_indigo` for compensation/org, `amber_warning` for risk/churn).
- **Human-Friendly Formatting (`frontend/src/utils/formatters.ts`)**: Presentation-layer utility formatting numbers (1.2K, 3.5M, currency) for non-technical users while preserving exact internal floating-point values.

---

## 12. Summary Index Table

| Module Path | Primary Classes / Functions | Primary Responsibility |
|---|---|---|
| `app/agent/graph.py` | `build_agent_graph`, `compile_agent_graph`, `_route_after_*` | LangGraph workflow compilation and conditional edge routing |
| `app/agent/nodes.py` | `AgentNodes`, `format_verified_result` | Graph execution nodes performing distinct agent workflow tasks and fallback formatting |
| `app/agent/state.py` | `AgentState` | Typed dictionary carrying request, schema, plan, validation, normalization, and execution state |
| `app/agent/runtime.py` | `AutonomousRuntime`, `PolicyEngine`, `AgentRouter`, `ModelRegistry`, `SkillRegistry`, `ToolRegistry` | Deterministic intent assessment, risk classification, routing, and tool registries |
| `app/agent/prompts.py` | `SYSTEM_PROMPT`, `INTENT_PROMPT`, `SQL_GENERATION_PROMPT`, `RESPONSE_PROMPT`, `APPROVAL_PROMPT`, `VALIDATION_FINDINGS_PROMPT`, `CLARIFICATION_PROMPT` | Dialect, role, and strict factuality prompts for LLM reasoning |
| `app/agent/observer.py` | `AgentObserver`, `AgentEvent`, `current_trace_id` | Real-time structured terminal observability, raw execution logging, and OpenTelemetry telemetry |
| `app/capabilities/safety.py` | `ReadAndValidateCapability`, `SafetyImpactReport` | Mandatory Read Before Write, dependency analysis, and post-execution verification |
| `app/capabilities/database.py` | `DatabaseCapability` (`execute_query`, `execute_with_verification`) | High-level database execution with audit completion isolation and verification |
| `app/capabilities/schema.py` | `SchemaCapability` (`discover`, `get_schema`, `update_*_description`) | High-level schema discovery and metadata enrichment |
| `app/connectors/normalization.py` | `normalize_value`, `normalize_row`, `normalize_rows` | Transforms database-native Python objects (dates, decimals, UUIDs, bytes) into JSON/LLM-safe primitives |
| `app/connectors/base.py` | `DatabaseConnector`, `QueryResult` | Connector interface abstraction with automatic result normalization and raw row preservation |
| `app/connectors/sql/postgresql.py` | `PostgreSQLConnector` | Concrete PostgreSQL connector using SQLAlchemy, timeout control, and result normalization |
| `app/execution/validator.py` | `SQLValidator`, `ValidationResult` | AST validation via SQLGlot; blocks DDL, procedural DO blocks, non-CRUD commands, multi-statements, and unconstrained WHERE clauses |
| `app/knowledge/business_semantics.py` | `analyze_business_semantics`, `BusinessContext`, `BusinessEntitySemantics` | Inactive/active domain analysis, entity semantics, business process mapping, KPIs, and prompt generation |
| `app/knowledge/service.py` | `DatabaseKnowledgeService` | High-level read API querying the versioned World 2 database intelligence store and business context |
| `app/knowledge/sync.py` | `DatabaseSyncService`, `schema_fingerprint` | Fast/deep target database synchronization and schema fingerprinting |
| `app/schema/models.py` | `DatabaseSchema`, `EntitySchema`, `FieldSchema`, `RelationshipSchema`, `FieldType` | Engine-agnostic canonical Pydantic schema models |
| `app/schema/formatter.py` | `format_schema_for_llm` | Compresses canonical schemas and business semantics into context-optimized prompt strings |
| `app/schema/retrieval.py` | `SchemaRetriever` | Selects relevant schema components for given requests |
| `app/schema/discovery/engine.py` | `SchemaDiscoveryEngine` | Introspects target database and persists versioned schema snapshots |
| `app/analytics/schemas.py` | `AnalyticsResult`, `DatasetPayload`, `KPIArtifact`, `ChartArtifact`, `ForecastArtifact`, `TableArtifact`, `AnomalyArtifact`, `InsightPayload` | Canonical Pydantic analytics contract (`analytics.v1`) with visual grammar and validation |
| `app/analytics/profiler.py` | `DataProfiler`, `ColumnProfile`, `DataProfile` | Statistical analysis, type inference, cardinality, skewness, outliers, and distribution profiling |
| `app/analytics/engine.py` | `AnalyticsEngine` | Analytical dataset computation, aggregations, trend forecasting, anomaly detection, and insight generation |
| `app/analytics/selector.py` | `VisualizationSelector` | Deterministic chart selection rule matrix, visual encoding assignment, and candidate ranking |
| `app/analytics/validator.py` | `AnalyticsValidator`, `ValidationSummary` | Verification of aggregations, non-empty dimensions, field resolution, and evidence validation |
| `app/conversation.py` | `ConversationService` | Manages conversation continuity, LLM-generated summaries, and natural approval decisions |
| `app/storage/models.py` | `ConnectionModel`, `SchemaModel`, `ExecutionModel`, `DatabaseProfileModel`, `ConversationModel`, `MessageModel`, `AnalyticsModel`, `ApprovalModel`, `init_db` | SQLAlchemy ORM tables for the local SQLite metadata database |
| `app/storage/repositories.py` | `ConnectionRepository`, `SchemaRepository`, `ExecutionRepository`, `DatabaseKnowledgeRepository`, `ConversationRepository`, `AnalyticsRepository`, `ApprovalRepository` | Repository CRUD layer encapsulating SQLite transactions with defensive JSON serialization and analytics persistence |
| `app/secrets.py` | `CredentialStore` | Operating-system `keyring` wrapper securing passwords away from SQLite |
| `app/exceptions.py` | `AppError`, `DangerousQueryError`, `SQLValidationError`, `ConnectionError`, `LLMError` | Centralized exception hierarchy |
| `app/llm/base.py` | `LLMProvider`, `LLMResponse` | Abstract vendor-neutral LLM provider interface |
| `app/llm/gemini.py` | `GeminiProvider` | Google Gemini API implementation supporting JSON structured output validation |
| `app/llm/groq.py` | `GroqProvider` | Groq API implementation supporting JSON structured output validation |
| `app/llm/tracker.py` | `TokenTracker`, `active_token_tracker`, `record_response_tokens` | Multi-call request-scoped and conversation-cumulative token tracking |
| `app/logging.py` | `setup_logging`, `get_logger` | Structured logging configuration with UTF-8 console stream reconfiguration |
| `app/config.py` | `Settings`, `get_settings` | Pydantic settings loading configuration from environment |
| `app/services.py` | `Services`, `create_services` | Service locator and dependency injection container |
| `app/main.py` | `create_app`, `lifespan`, `start` | FastAPI application factory, lifespan management, and server runner |
| `app/api/routes/connections.py` | `create_connection_routes` | REST endpoints for connections, discovery, sync, business context, quick prompts, and table records |
| `app/api/routes/conversations.py` | `create_conversation_routes` | REST endpoints for multi-turn conversation history and message tracking |
| `app/api/routes/interactions.py` | `create_interaction_routes` | REST endpoints for natural language interactions, approvals, and execution tracking |
| `app/api/schemas/api_schemas.py` | `InteractionResponse`, `InteractionTechnicalDetails`, `BusinessContextResponse`, `QuickPromptsResponse`, `TableDataResponse`, etc. | Pydantic API response and request contracts |
| `frontend/src/App.tsx` | `App` | Central single-page application coordinator managing active connection, schema, chat history, and views |
| `frontend/src/api.ts` | `api`, `request` | Typed HTTP client encapsulating backend API routes for connections, discovery, conversations, and interactions |
| `frontend/src/types.ts` | `Connection`, `SchemaResponse`, `InteractionResponse`, `ChatMessage`, `BusinessContext`, etc. | TypeScript interface definitions mirroring backend API schemas and UI states |
| `frontend/src/types/analytics.ts` | `AnalyticsResult`, `DatasetPayload`, `KPIArtifact`, `ChartArtifact`, `InsightPayload`, `ChartType` | TypeScript contracts for canonical analytics specifications |
| `frontend/src/components/Navbar.tsx` | `Navbar` | Top navigation header with database selector, status indicator, token badge, and view switching |
| `frontend/src/components/ChatInterface.tsx` | `ChatInterface` | Conversational workspace with dynamic quick prompts, natural responses, approval prompts, and drawer toggles |
| `frontend/src/components/analytics/AnalyticsCardContainer.tsx` | `AnalyticsCardContainer` | Unified message bubble analytics container with single-record suppression and CSV export |
| `frontend/src/components/analytics/ChartRenderer.tsx` | `ChartRenderer` | Recharts visualization engine supporting 12+ chart types, drill-down record inspector modal, and executive color themes |
| `frontend/src/components/ConversationHistory.tsx` | `ConversationHistory` | Left-sidebar conversation drawer with session list, resume capability, and new chat creation |
| `frontend/src/components/ConnectionManager.tsx` | `ConnectionManager` | Dedicated database connection manager for testing, inline renaming, schema sync, and deletion |
| `frontend/src/components/ConnectionModal.tsx` | `ConnectionModal` | Dialog modal for configuring and saving new PostgreSQL database connections |
| `frontend/src/components/FluffyAvatar.tsx` | `FluffyAvatar`, `determineMessageFluffyState` | Animated mascot avatar system with 24 emotional/activity states dynamically driven by chat context |
| `frontend/src/components/SchemaInspector.tsx` | `SchemaInspector` | Interactive schema explorer displaying tables, columns, data types, nullability, and foreign key relations |
| `frontend/src/components/TableExplorer.tsx` | `TableExplorer` | Container view for inspecting discovered tables and initiating live table data browsing |
| `frontend/src/components/DataTable.tsx` | `DataTable` | Paginated live record data grid with column sorting, search filtering, and row statistics |
| `frontend/src/components/TechnicalDetailsDrawer.tsx` | `TechnicalDetailsDrawer` | Diagnostics panel inspecting executed SQL, latency, safety impact reports, verification, and token usage |
| `frontend/src/components/QueryResultsDrawer.tsx` | `QueryResultsDrawer` | Interactive drawer for inspecting full query result sets with horizontal scrolling |
| `frontend/src/components/TokenBadge.tsx` | `TokenBadge` | Header badge displaying interaction and conversation token consumption with breakdown popover |
| `frontend/src/components/MarkdownRenderer.tsx` | `MarkdownRenderer` | GitHub-flavored markdown renderer with syntax-highlighted code blocks, copy buttons, and responsive tables |
| `frontend/src/utils/colorThemes.ts` & `formatters.ts` | `COLOR_THEMES`, `getColorTheme`, `formatCompactNumber` | Curated executive color palettes and non-technical presentation-layer number formatting |
| `tests/` | 218 automated test cases across 28 test modules | Full active regression, analytics, safety, validation repair, and chat continuity evaluation suite |

