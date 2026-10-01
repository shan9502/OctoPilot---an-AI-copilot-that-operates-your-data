# Updated Plan — Autonomous CRUD Intelligence Agent

**Goal:** evolve the current deterministic LangGraph CRUD workflow into a **local, autonomous agent runtime** that can understand user goals, decide how to accomplish them, select skills/tools/models, execute safely, verify results, recover from failures, and learn from previous executions.

---

## Phase 1 — Agent Runtime Foundation

Keep **LangGraph** as the orchestration/runtime layer.

Replace the fixed pipeline:

```text
Intent → SQL → Validate → Execute → Respond
```

with:

```text
Request
   ↓
Understand
   ↓
Assess
   ↓
Plan / Decide
   ↓
Act
   ↓
Observe
   ↓
Verify
   ↓
Finish / Replan
```

Implement a persistent `AgentState` containing:

```text
goal
intent
constraints
risk
complexity
plan
current_step
available_capabilities
selected_skills
selected_tools
context
memory
actions
observations
errors
validation
approval
execution_result
verification
final_answer
```

---

# Phase 2 — Intelligence Layer

Create separate logical components:

### 1. Intent Model

Determine:

```text
read
create
update
delete
analysis
diagnostic
cleanup
multi-step task
```

### 2. Complexity Model

Classify:

```text
simple
medium
complex
```

### 3. Risk Model

Classify:

```text
safe
moderate
high
critical
```

### 4. Agent Router

Decide:

```text
direct execution
planned execution
autonomous agent loop
human approval
```

---

# Phase 3 — Model Router

Create a `ModelRegistry`.

Support different model roles:

```text
FAST_MODEL
REASONING_MODEL
PLANNING_MODEL
TOOL_SELECTION_MODEL
VERIFICATION_MODEL
MEMORY_MODEL
RESPONSE_MODEL
EMBEDDING_MODEL
RERANKER_MODEL
```

Initially several roles can use the same LLM.

Later allow the **Model Router** to dynamically choose based on:

```text
task complexity
latency
cost
required reasoning
context size
accuracy
```

---

# Phase 4 — Skill System

Create a **Skill Registry**.

Example:

```text
read_records
create_record
update_records
delete_records
search_records
aggregate_data
compare_records
detect_duplicates
data_cleanup
data_validation
database_diagnostics
schema_analysis
```

Each skill should define:

```text
name
description
when_to_use
required_tools
input_schema
output_schema
risk
permissions
constraints
```

The agent should retrieve/select skills dynamically.

---

# Phase 5 — Dynamic Tool System

Convert your current capabilities into actual tools.

Example:

```text
get_schema
inspect_table
query_database
insert_record
update_record
delete_record
count_records
explain_query
validate_sql
inspect_constraints
inspect_indexes
```

Build:

```text
Tool Registry
      ↓
Tool Retrieval
      ↓
Tool Selection
      ↓
Tool Execution
```

Use embeddings to retrieve candidate tools instead of exposing every tool to the LLM.

---

# Phase 6 — Capability Retrieval

Create separate indexes for:

```text
Skills
Tools
Database schema
Documentation
Memory
Past successful executions
```

Pipeline:

```text
User Goal
   ↓
Embedding
   ↓
Retrieve relevant capabilities
   ↓
Rerank
   ↓
LLM selects
```

This becomes your first **agentic capability-selection system**.

---

# Phase 7 — Autonomous Planning

Introduce a planner.

Example:

```text
User:
"Find duplicate customers and safely clean them."

Planner:

1. Inspect customer schema
2. Identify duplicate candidates
3. Analyze duplicate groups
4. Determine safe merge/delete strategy
5. Generate modification plan
6. Validate plan
7. Request approval if required
8. Execute
9. Verify
10. Report
```

Represent plans as structured tasks/DAGs rather than plain text.

---

# Phase 8 — Agent Loop

Introduce controlled autonomy:

```text
OBSERVE
   ↓
THINK
   ↓
PLAN
   ↓
SELECT SKILL
   ↓
SELECT TOOL
   ↓
ACT
   ↓
OBSERVE RESULT
   ↓
VERIFY
   ↓
DONE?
 ├── YES → Finish
 └── NO  → Replan
```

Hard limits:

```text
max_iterations
max_tool_calls
max_replans
max_repair_attempts
execution_timeout
token_budget
```

---

# Phase 9 — SQL Intelligence

Keep **SQLGlot** as deterministic validation.

Upgrade SQL handling to:

```text
Schema understanding
      ↓
SQL planning
      ↓
SQL generation
      ↓
SQLGlot parsing
      ↓
SQL safety validation
      ↓
Policy validation
      ↓
Risk assessment
      ↓
Execution
```

Add:

```text
SQL explanation
SQL optimization
query cost estimation
affected-row estimation
transaction strategy
rollback strategy
```

---

# Phase 10 — Safety / Policy Engine

Separate:

```text
LLM decision
```

from:

```text
authorization
```

Create deterministic policies.

Example:

```text
SELECT → automatic

INSERT → automatic / configurable

UPDATE one row → automatic

UPDATE many rows → confirmation

DELETE → confirmation

mass DELETE → blocked/explicit approval

schema modification → blocked
```

Database credentials should also enforce permissions independently.

---

# Phase 11 — Human-in-the-Loop

Only interrupt when necessary.

```text
Agent
 ↓
Risk assessment
 ↓
Safe?
 ├── Yes → execute
 └── No
      ↓
  Explain action
      ↓
  User approval
      ↓
  Execute
```

The agent should decide **when human intervention is necessary**, but the policy engine determines which actions actually require it.

---

# Phase 12 — Verification

Every meaningful action gets verified.

```text
Action
 ↓
Execution
 ↓
Observation
 ↓
Verification
```

Examples:

```text
UPDATE:
expected rows = 10
actual rows = 10

DELETE:
requested = 3
deleted = 3

CREATE:
record exists + constraints valid

SELECT:
result actually satisfies requested intent
```

Use deterministic verification where possible and an LLM verifier where semantic verification is needed.

---

# Phase 13 — Self-Repair

When something fails:

```text
Error
 ↓
Diagnose
 ↓
Determine cause
 ↓
Repair plan
 ↓
Regenerate action
 ↓
Validate
 ↓
Retry
```

Example:

```text
SQL error
 ↓
Schema inspection
 ↓
Identify incorrect column
 ↓
Correct SQL
 ↓
Validate
 ↓
Retry
```

Limit retries.

---

# Phase 14 — Memory

Implement three layers:

### Working memory

Current task.

### Episodic memory

Past executions:

```text
task
plan
tools
result
errors
successful repair
```

### Semantic memory

Stable knowledge:

```text
database relationships
user preferences
known procedures
learned conventions
```

Use:

```text
embedding retrieval
+
reranking
+
metadata filtering
```

---

# Phase 15 — Context Engine

Create a dedicated `ContextBuilder`.

Instead of:

```text
Everything → LLM
```

use:

```text
Goal
 ↓
Context Engine
 ├── relevant schema
 ├── relevant skills
 ├── relevant tools
 ├── relevant memories
 ├── previous observations
 └── current plan
 ↓
LLM
```

This becomes responsible for controlling context size and relevance.

---

# Phase 16 — Multi-Agent Capability

Only after the single agent works well.

Introduce specialized subagents:

```text
              Supervisor
                  │
       ┌──────────┼──────────┐
       ▼          ▼          ▼
 Schema Agent   SQL Agent   Data Agent
                              │
                         Verification
```

The supervisor delegates only when useful.

Avoid permanent multi-agent conversations.

---

# Phase 17 — MCP

Expose your capabilities through **MCP** where useful:

```text
MCP Server
 ├── Database tools
 ├── Schema tools
 ├── Analysis tools
 └── Diagnostics
```

Your agent becomes capable of discovering standardized tools instead of depending entirely on hardcoded integrations.

---

# Phase 18 — Event-Driven Autonomy

Move beyond:

```text
User → Agent
```

toward:

```text
Event → Agent
```

Examples:

```text
database change
scheduled task
threshold exceeded
data anomaly
failed operation
user-defined trigger
```

Example:

```text
Every morning
 ↓
Agent inspects database
 ↓
Detects anomalies
 ↓
Analyzes
 ↓
Reports
```

---

# Phase 19 — Evaluation System

Record every agent trace.

Measure:

```text
intent accuracy
routing accuracy
skill selection
tool selection
SQL correctness
SQL safety
plan quality
execution success
verification accuracy
repair success
memory usefulness
latency
token usage
cost
```

Create a benchmark:

```text
100–500 CRUD tasks
+
expected outcomes
+
expected safety behavior
```

Run the benchmark after every architecture/model change.

---

# Phase 20 — Adaptive Intelligence

Eventually allow the system to learn:

```text
Task
 ↓
Available models
 ↓
Model Router
 ↓
Execution
 ↓
Outcome
 ↓
Evaluation
 ↓
Routing statistics
```

Learn which model/strategy performs best for:

```text
simple CRUD
complex queries
data analysis
cleanup
diagnostics
ambiguous requests
large datasets
```

This creates a **model + strategy routing layer**.

---

# Target Architecture

```text
                         USER / EVENT
                              │
                              ▼
                       INTENT MODEL
                              │
                              ▼
                    COMPLEXITY + RISK
                              │
                              ▼
                         AGENT ROUTER
                              │
             ┌────────────────┼────────────────┐
             ▼                ▼                ▼
          DIRECT           PLANNER          AGENT LOOP
                              │                │
                              └───────┬────────┘
                                      ▼
                               CONTEXT ENGINE
                                      │
                    ┌─────────────────┼─────────────────┐
                    ▼                 ▼                 ▼
                 MEMORY            SKILLS            SCHEMA
                 RETRIEVAL        RETRIEVAL         RETRIEVAL
                    │                 │                 │
                    └─────────────────┼─────────────────┘
                                      ▼
                              TOOL RETRIEVAL
                                      │
                                      ▼
                              TOOL SELECTION
                                      │
                                      ▼
                               REASONING MODEL
                                      │
                                      ▼
                                ACTION PLAN
                                      │
                                      ▼
                              POLICY ENGINE
                                      │
                              ┌───────┴────────┐
                              ▼                ▼
                           APPROVED         APPROVAL
                              │                │
                              └───────┬────────┘
                                      ▼
                                  EXECUTION
                                      │
                                      ▼
                                  OBSERVE
                                      │
                                      ▼
                                  VERIFY
                                      │
                            ┌─────────┴─────────┐
                            ▼                   ▼
                           DONE               FAILED
                            │                   │
                            ▼                   ▼
                         RESPONSE            REPAIR
                                                │
                                                └──→ REPLAN
```

## Build order

```text
01  AgentState redesign
02  Intent + complexity + risk models
03  Agent Router
04  Model Registry / Model Router
05  Skill Registry
06  Tool Registry
07  Tool/Skill retrieval
08  Context Engine
09  Planner
10  Autonomous agent loop
11  SQL intelligence
12  Policy + safety engine
13  Human approval
14  Verification
15  Self-repair
16  Memory
17  Evaluation/tracing
18  Subagents
19  MCP
20  Event-driven autonomy
21  Adaptive model/strategy routing
```

**Final target:** not a CRUD chatbot, but a **local autonomous database agent runtime** where the user provides a goal and the system independently determines the required knowledge, skills, tools, reasoning depth, execution plan, safety checks, actions, verification, and recovery path.

---

# Database Intelligence & Synchronization Addendum

## Principle

The agent maintains two strictly separate worlds:

```text
WORLD 1 — Target Database       WORLD 2 — Local Agent Store
authoritative application data  database model, plans, memory, traces
actual schema and constraints   SQLite-backed agent intelligence
```

Chat requests retrieve World 2 knowledge and never trigger target-database
rediscovery. The target database remains authoritative; the local model is a
versioned, refreshable representation of it.

## Onboarding lifecycle

```text
Configure connection → secure credential store → fast/deep sync
→ discover metadata → publish database knowledge → agent ready
→ chat retrieves knowledge → explicit/manual sync when required
```

## New implementation milestones

### M13 — Autonomous runtime foundation

* [x] Expand `AgentState` with goal, constraints, complexity, risk, route, plan, actions, observations, approval, context, memory, and runtime counters.
* [x] Implement deterministic intent, complexity, and risk assessment as an LLM-independent baseline.
* [x] Implement an agent router (`direct`, `planned`, `autonomous`, `approval`).
* [x] Add a role-based `ModelRegistry`; roles can initially share the configured LLM.
* [x] Add local skill and tool registries with deterministic candidate retrieval.
* [x] Add deterministic policy gating: destructive actions require approval and DDL is blocked.
* [ ] Replace the existing deterministic LangGraph execution path with the bounded plan/act/observe/replan loop.
* [ ] Add structured DAG plans, repair actions, and enforced iteration/token/tool-call budgets to the executing graph.
* [ ] Add an approval-token API that can execute an exactly reviewed, short-lived proposed action.

### M14 — Database intelligence store

* [x] Keep agent state in a dedicated SQLite database, separate from the target database.
* [x] Store database profiles, sync runs, versioned entity projections, authoritative relationship graph edges, and separate AI inferences.
* [x] Preserve the distinction: `DATABASE FACT ≠ AI INFERENCE ≠ USER MEMORY`.
* [x] Publish an `Agent Database Profile` with target type, supported capabilities, fingerprint, and feature flags.
* [x] Implement `DatabaseKnowledgeService` for profile, table, relationship, column, capability, and relevant-schema retrieval.
* [ ] Add conversation, episodic, semantic, procedural, user-memory, plan, approval, evaluation, and vector-index tables.
* [ ] Add local vector retrieval/reranking (`sqlite-vec` initially) when lexical retrieval no longer provides sufficient recall.

### M15 — Database synchronization

* [x] Implement explicit fast/deep synchronization runs with audit status and schema fingerprints.
* [x] Publish canonical schema snapshots and rebuild the local authoritative graph atomically on synchronization.
* [x] Add low-confidence, explainable name-based semantic inferences, stored separately from facts.
* [x] Ensure `/interactions` consumes stored schema intelligence and returns onboarding guidance when none exists.
* [x] Expose explicit discovery, synchronization, and database-profile APIs.
* [ ] Implement incremental change detection that avoids a full discovery when the schema fingerprint is unchanged.
* [ ] Add safe, configurable data profiling (counts, null/distinct rates, ranges, distributions) without retaining raw sensitive data.
* [ ] Discover and model views, functions, procedures, triggers, sequences, permissions, extensions, and engine-specific capabilities.

### M16 — Credential boundary

* [x] Remove database passwords from SQLite connection metadata.
* [x] Store/retrieve/delete passwords through the OS credential store and inject them only for an in-memory connection attempt.
* [ ] Add connection-level credential rotation and a production secret-store adapter for non-desktop deployment.

### M17 — Conversational continuity and human language

* [x] Add connection-scoped conversations and persisted user/assistant messages.
* [x] Return a `conversation_id` on every interaction and accept it on the next turn.
* [x] Generate and persist a compact LLM-maintained conversation summary after every completed turn; use a deterministic fallback if the model is unavailable.
* [x] Feed the stored conversation summary into intent and SQL planning prompts.
* [x] Keep user-facing replies non-technical; expose SQL, execution outcomes, approval state, and errors only through `technical_details`.
* [x] Treat internal IDs, codes, keys, and sequence values as agent-owned implementation details rather than user clarifications.
* [x] Persist an exact proposed write as a pending approval and allow a later `yes`/`cancel` in the same conversation to resolve it.
* [x] Revalidate the exact approved action immediately before execution.
* [ ] Add expiry, display-safe action summaries, and idempotency keys to pending approvals.
* [ ] Add a generic identifier-resolution tool that introspects existing ID patterns and reserves collision-free values under concurrent writes.

## API additions

```text
POST /connections/{id}/discover       # initial fast onboarding sync
POST /connections/{id}/sync?deep=true # explicit fast/deep refresh
GET  /connections/{id}/profile        # non-secret agent database profile
POST /interactions                    # retrieves knowledge; never rediscovers
```

Interaction responses use this shape:

```text
connection_id + conversation_id + user_message + response
technical_details (SQL, execution, approval, and error diagnostics)
```

## Current retrieval strategy

The runtime uses deterministic local keyword retrieval for schema, skills, and
tools. This deliberately avoids introducing a vector database before the
stored corpus needs it; the interface is isolated so an embedded vector index
and reranker can replace it later without changing agent callers.
