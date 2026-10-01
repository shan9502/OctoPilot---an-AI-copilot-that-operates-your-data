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

Configure `GEMINI_API_KEY` (or `GROQ_API_KEY`) in `.env`, then use the API in this order:

1. `POST /connections` registers non-secret connection metadata and stores the
   supplied password in the OS credential manager.
2. `POST /connections/{id}/test` checks target connectivity.
3. `POST /connections/{id}/discover` performs the initial fast sync and
   publishes local database intelligence.
4. `POST /interactions` retrieves the stored schema/profile; it does not
   rediscover the database on each request. Its response includes a
   `conversation_id`; send it back on the next request to retain continuity.
5. `POST /connections/{id}/sync?deep=true` performs an explicit deeper refresh.

`GET /connections/{id}/profile` exposes the agent's non-secret world model.

## Safety status

Read queries proceed through SQLGlot validation. Policy-routed writes create a
pending approval. Replying `yes` with the same `conversation_id` revalidates and
executes that exact change; replying `cancel` leaves data untouched. SQL and
diagnostic information is placed in `technical_details`, not the human-facing
response.

## Verification

```powershell
uv run pytest -q
uv run ruff check app tests
```

## Frontend (React + TypeScript + Vite)

The UI provides a natural-language conversational interface, interactive tabular database view with controlled 50-row pagination, real-time Markdown rendering, safety approval confirmation cards, and token usage diagnostics.

### Running the Frontend

```powershell
cd frontend
npm install
npm run dev
```

The frontend will be available at `http://localhost:5173`, with API proxying configured to the FastAPI backend running at `http://localhost:8000`.

To build the production frontend bundle:

```powershell
cd frontend
npm run build
```

