# CRUD Automation Agent

A local FastAPI/LangGraph database agent that maintains a versioned model of a
target SQL database, then uses that model for safe natural-language CRUD work.

## Design boundary

`data/platform.db` is the agent's local SQLite store for connection metadata,
schema snapshots, database intelligence, and execution history. It never holds
target business data. Target-database passwords are stored through the OS
credential store (`keyring`), not in SQLite.

## Run locally

```powershell
uv sync --extra dev
uv run start
```

Configure `GROQ_API_KEY` in `.env`, then use the API in this order:

1. `POST /connections` registers non-secret connection metadata and stores the
   supplied password in the OS credential manager.
2. `POST /connections/{id}/test` checks target connectivity.
3. `POST /connections/{id}/discover` performs the initial fast sync and
   publishes local database intelligence.
4. `POST /interactions` retrieves the stored schema/profile; it does not
   rediscover the database on each request.
5. `POST /connections/{id}/sync?deep=true` performs an explicit deeper refresh.

`GET /connections/{id}/profile` exposes the agent's non-secret world model.

## Safety status

Read queries proceed through SQLGlot validation. Policy-routed writes stop for
approval rather than executing automatically. The future approval-token API is
tracked in [implementation_plan.md](implementation_plan.md).

## Verification

```powershell
uv run pytest -q
uv run ruff check app tests
```
