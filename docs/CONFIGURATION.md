# Configuration reference

All configuration comes from environment variables. Docker Compose reads them from the repo-root `.env` (copy `.env.example`; never commit `.env`).
For local development without Docker, the defaults below apply, and the AI service also reads `ai-service/.env` if present.

## Required in Compose

| Variable | Used by | Notes |
|---|---|---|
| `DB_PASSWORD` | postgres, backend, ai-service | Compose refuses to start without it |
| `JWT_SECRET` | backend | Signs login tokens (HS256). ≥ 32 bytes; startup fails otherwise. `openssl rand -hex 32` |
| `INTERNAL_API_TOKEN` | backend, ai-service | Shared secret for backend → AI service calls and the MCP endpoint. `openssl rand -hex 32` |

## Optional

| Variable | Used by | Default | Notes |
|---|---|---|---|
| `DB_NAME`, `DB_USER` | all | `opspilot` | |
| `DB_HOST`, `DB_PORT` | backend (local dev) | `localhost`, `5432` | Compose sets the host |
| `DATABASE_URL` | ai-service | `postgresql://opspilot:opspilot@localhost:5432/opspilot` | Compose builds it from `DB_*` |
| `AI_SERVICE_URL` | backend | `http://localhost:8000` | Compose: `http://ai-service:8000` |
| `ANTHROPIC_API_KEY` | ai-service | empty | Enables Claude for reasoning. Without it, the deterministic heuristic provider runs |
| `OPSPILOT_LLM_PROVIDER` | ai-service | empty | `anthropic` or `heuristic`. Empty: `anthropic` if a key is set, else `heuristic` |
| `VOYAGE_API_KEY` | ai-service | empty | Enables Voyage embeddings for RAG and memory. Without it, the offline hashing embedder runs. Changing it re-embeds the corpus at the next start |
| `VOYAGE_MODEL` | ai-service | `voyage-3.5` | Must produce 1024-dimensional vectors |
| `OPSPILOT_TOOL_TRANSPORT` | ai-service | `local` (Compose: `mcp`) | `mcp` calls tools through the MCP server; `local` calls them in process |
| `OPSPILOT_MCP_URL` | ai-service | `http://127.0.0.1:8000/mcp/` | MCP endpoint for the `mcp` transport |
| `OPSPILOT_RECONCILER_ENABLED` | backend | `true` | Background sync of investigation state from the AI service. The test suite sets it to `false` |
| `OPSPILOT_RECONCILER_INTERVAL` | backend | `5s` | Reconciler delay between runs |
| `BACKEND_URL` | Vite dev proxy | `http://localhost:8080` | |

## Credentials for the optional AI integrations

Nothing in this repo needs a cloud account to run; every test and the benchmark use the offline providers.
To use Claude, set `ANTHROPIC_API_KEY` in `.env` (create a key in the Claude Console) and restart the AI service. The System status
card on the Stats page shows which provider, embedder and tool transport are in effect and whether a key is configured (never the key itself).

Secrets are never sent to the frontend, never logged, and `/internal/config` reports only whether a key is present.
