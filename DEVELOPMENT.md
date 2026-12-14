# Development

## Prerequisites
Java 21, Node 24+, [uv](https://docs.astral.sh/uv/), and either Docker or Homebrew `postgresql@17` + `pgvector`.

## Docker on macOS (Colima)
Every command in this section was run while setting up the project (macOS, Apple Silicon), except where marked *not verified*.

```bash
brew install colima docker docker-compose
mkdir -p ~/.docker
# Lets `docker compose` find the Homebrew plugin. Merge this key by hand if ~/.docker/config.json already exists.
echo '{ "cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"] }' > ~/.docker/config.json
colima start --cpu 4 --memory 6 --disk 30      # start this again after each reboot
colima status
docker info
```
To stop it: `colima stop` *(not verified)*. Colima doesn't start at login unless you run `brew services start colima`.

## Run everything with Docker
```bash
cp .env.example .env                 # then set DB_PASSWORD, JWT_SECRET, INTERNAL_API_TOKEN (e.g. `openssl rand -hex 32`)
docker compose up --build -d         # UI at http://localhost:3000, backend API at http://localhost:8080
docker compose ps                    # postgres and ai-service show (healthy)
curl localhost:3000/actuator/health  # 200 + status UP when the whole chain works
scripts/smoke-test.sh                # 21 end-to-end checks (creates throwaway orgs)
```

| Task | Command |
|---|---|
| Logs (all or one service) | `docker compose logs`, `docker compose logs backend` (add `-f` to follow) |
| Restart one service | `docker compose restart backend` |
| Stop / start one service | `docker compose stop ai-service`, `docker compose start ai-service` |
| Rebuild after code changes | `docker compose up --build -d` |
| Stop everything (keeps data) | `docker compose down` |
| Stop everything and **delete the database** | `docker compose down -v` *(not verified on purpose, because it destroys data)* |

**Persistent storage.** PostgreSQL data lives in the named volume `opspilot_pgdata`. It survives
`docker compose down` and `up` (verified: a test row and the Flyway history were still there afterwards). Only `down -v` removes it.

**Not exposed on the host:** PostgreSQL and the AI service. Run SQL with
`docker compose exec postgres psql -U opspilot -d opspilot`.

### Troubleshooting
- **`docker: unknown command: docker compose`** means the plugin path is missing from `~/.docker/config.json` (see above).
- **`Cannot connect to the Docker daemon`** means Colima isn't running. Run `colima start`.
- **Port 3000 or 8080 already in use:** find the process with `lsof -nP -iTCP:8080 -sTCP:LISTEN`, then stop it.
  The Docker stack doesn't use 5432, so it runs alongside `scripts/dev-db.sh`.
- **Health returns 503:** component details are only returned with a token:
  `curl localhost:3000/actuator/health -H "Authorization: Bearer <token>"`, then check `components`. `aiService: DOWN` with `ResourceAccessException`
  means the AI service isn't running. `db: DOWN` means PostgreSQL is down. All services have `restart: unless-stopped` and recover by themselves once a dependency returns.
- **UI shows "Backend unreachable":** nginx can't reach Spring Boot and returns 504 after its 3-second connect timeout. Check `docker compose logs backend`.

## Run locally without Docker
Stop the Docker backend first if it's running (`docker compose stop backend frontend`), because both use port 8080. Use one terminal per service:
```bash
scripts/dev-db.sh start                                    # PostgreSQL on localhost:5432 (db/user: opspilot)
cd ai-service && uv run uvicorn app.main:app --port 8000 --reload
cd backend && ./mvnw spring-boot:run                       # :8080, runs Flyway migrations on start
cd frontend && npm install && npm run dev                  # http://localhost:5173, proxies /api and /actuator to :8080
```
Stop the database with `scripts/dev-db.sh stop`. Its data lives in `.local/pgdata`, which is gitignored.
Check the local stack with `scripts/smoke-test.sh http://localhost:5173` (verified).

Local defaults match on both sides (`INTERNAL_API_TOKEN=dev-internal-token`, a dev-only JWT secret). The AI service reads
only `ai-service/.env`, never the repo-root `.env`, which belongs to Docker.

All settings come from environment variables with local defaults:

| Var | Used by | Default |
|---|---|---|
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` | backend | localhost / 5432 / opspilot / opspilot / opspilot |
| `DATABASE_URL` | ai-service | `postgresql://opspilot:opspilot@localhost:5432/opspilot` |
| `AI_SERVICE_URL` | backend | `http://localhost:8000` |
| `JWT_SECRET` | backend | dev-only value (required in Compose, ≥ 32 bytes) |
| `INTERNAL_API_TOKEN` | backend, ai-service | `dev-internal-token` (required in Compose) |
| `BACKEND_URL` | Vite dev proxy | `http://localhost:8080` |

`ai-service` also reads `ai-service/.env` if it exists (python-dotenv). The optional AI variables (`ANTHROPIC_API_KEY`, `VOYAGE_API_KEY`,
`OPSPILOT_LLM_PROVIDER`, `OPSPILOT_TOOL_TRANSPORT`, ...) are listed in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Tests
`scripts/dev-db.sh start` first: the Python and Spring Boot tests use the separate `opspilot_test` database.
```bash
cd ai-service && uv run pytest     # 81: tools, simulator, RAG, memory, LLM provider (fake client), investigations, MCP, API
cd backend && ./mvnw test          # 24: auth, tenancy, lifecycle, investigations, approvals, audit, AI client contract
cd frontend && npm test            # 13: API client, login, incident detail, investigation workspace
scripts/smoke-test.sh              # 21 HTTP checks against a running stack
scripts/e2e.sh                     # 3 full investigations (create → investigate → approve → resolved) against a running stack
```

Benchmark (writes `ai-service/eval-results/benchmark.{md,json}`; see [docs/EVALUATION.md](docs/EVALUATION.md)):
```bash
cd ai-service && DATABASE_URL=postgresql://opspilot:opspilot@localhost:5432/opspilot_test uv run python -m app.eval.benchmark
```

Note: if your shell exports a stale `VIRTUAL_ENV`, uv prints a warning and ignores it. Run `unset VIRTUAL_ENV` to silence it.
