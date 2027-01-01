# SteadyAI

### AI-Native Preventive Health, Nutrition & Community Coaching Platform

**SteadyAI** is an AI-assisted community health and habit-formation platform designed for sustainable preventive wellness, personalized nutrition tracking, and peer accountability.

It unites members in community groups around structured 30-day consistency challenges, powered by contextual AI micro-education, multimodal meal estimation, certified coach triage, and a hardened FastAPI + MCP backend.

---

## Key Features

- **Community Groups & 30-Day Challenges:** Peer community groups with low-friction daily micro-task check-ins (`Completed`, `Partial`, `Skipped`), daily wellness check-ins, and weekly reflections.
- **Multimodal AI Nutrition Tracking:** Log meals via photo or text with macro and micronutrient persistence using Gemini, OpenAI, or Groq (with strict per-user BYOK isolation when users configure their own keys).
- **Interactive AI Health Coach:** Context-aware assistant with clinical safety guardrails routing acute/medical prompts to licensed care guidance.
- **Certified Coach Triage Dashboard:** Roster, review queue, feedback dispatch, and bounded member health/nutrition/workout reports.
- **Workout & Activity Tracking:** Workouts, session summaries, preferences, exercise media assets, and Android Health Connect sync.
- **Model Context Protocol (MCP) & OAuth:** Hardened OAuth 2.1 + PKCE (`S256`) flow backed by Redis and JSON-RPC 2.0 MCP tools/widgets served at both root (`/mcp`, `/oauth/*`) and `/api` aliases.
- **Wellness Store:** Product catalog, cart, wishlist, order history, and demo checkout (atomic row locking; `PENDING` payment status unless `PAYMENTS_ENABLED=true`).
- **Notifications & Standalone Reminder Worker:** In-app notification inbox, reply rate-limiting/cooldowns, and a timezone-aware standalone worker (`python -m app.worker`, disabled by default until a real external sender is wired).

---

## Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend Web** | [Next.js 15](https://nextjs.org/) & [React 19](https://react.dev/) | Responsive web portal (`frontend/web/`) |
| **Frontend Mobile** | [React Native](https://reactnative.dev/) & [Expo](https://expo.dev/) | Cross-platform mobile app (`frontend/mobile/`) |
| **Frontend Android** | Kotlin / Retrofit / WorkManager | Native Android shell (`frontend/android/`) |
| **Backend API** | [FastAPI](https://fastapi.tiangolo.com/) & Python 3.12 (`backend_py/`) | Primary REST API, MCP/OAuth server, and reminder worker |
| **Legacy Backend** | Fastify 5.x & TypeScript (`src/`) | Retained in repo for rollback reference only |
| **Database & Migrations** | PostgreSQL 16 ([Neon](https://neon.tech/) or Docker) & SQLAlchemy 2.0 + Alembic | 39 tables, 26 native enums, async `asyncpg` |
| **State & Rate Limiting** | [Redis 7](https://redis.io/) | `RedisOAuthStateStore` (`GETDEL`) and `slowapi` rate limits |
| **AI Providers** | Gemini (`gemini-2.0-flash`), OpenAI (`gpt-4.1-mini`), Groq (`llama-3.3-70b-versatile`) | Meal vision, habit coaching, and contextual education |
| **Reverse Proxy** | [Caddy 2](https://caddyserver.com/) | Automatic TLS termination in `docker-compose.yml` |

---

## Running the Python/FastAPI Backend Locally

### Prerequisites
- Python 3.12 and [`uv`](https://docs.astral.sh/uv/)
- PostgreSQL 16 (local or Neon)
- Redis 6.2+ (optional in development; **required** in `APP_ENV=production`)
- Node.js 20+ (only for running `frontend/web`, `frontend/mobile`, or the legacy `src/` backend)

### 1. Install Dependencies & Configure Environment
```bash
cd backend_py
uv sync
```

Copy `.env.production.example` from the repo root to `.env` (there is no separate `backend_py/.env.example`) or export environment variables in your shell and set at least `DATABASE_URL` and `DIRECT_URL`. In `development`, `JWT_SECRET` gets a per-process random fallback if unset; in `production`, `JWT_SECRET` (`>= 32` chars), `DATABASE_URL`, `REDIS_URL`, and `API_KEY_ENCRYPTION_KEY` (valid Fernet key) are mandatory.

### 2. Apply Database Migrations
Migrations never run automatically on app startup:

- **Fresh empty database:**
  ```bash
  cd backend_py
  uv run alembic upgrade head
  uv run alembic check
  ```
- **Existing Prisma-migrated database (through `20261211150000`):**
  ```bash
  cd backend_py
  uv run alembic stamp 0002_origin_main_catchup
  uv run alembic check
  ```

### 3. Start the API Server
```bash
cd backend_py
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 3000
```

Health check endpoint: `GET http://localhost:3000/api/health`.

### 4. Standalone Reminder Worker (Optional)
```bash
cd backend_py
uv run python -m app.worker --once --batch-size 100
# Or continuous polling:
uv run python -m app.worker --poll-interval 60 --batch-size 100
```

> Note: No real external email/push/SMS sender is wired yet. In `APP_ENV=production`, console/in-app dispatchers refuse to mark rows `SENT`, and `app.worker` refuses to start without a real sender configured.

### 5. Frontend Web & Mobile
```bash
# Web portal (http://localhost:3001)
cd frontend/web
npm install
npm run dev

# Mobile app (Expo)
cd frontend/mobile
npm install
npx expo start
```

---

## Production Deployment (`docker-compose.yml`)

See [`docs/RUNBOOK.md`](./docs/RUNBOOK.md) for full cutover, database migration, `UserApiKeys` encryption, smoke-check, and rollback instructions.

1. Copy `.env.production.example` to `.env` and fill in all required values, including:
   - `APP_ENV=production`, `DATABASE_URL`, `DIRECT_URL`, `REDIS_URL`
   - `JWT_SECRET` (`>= 32` chars), `API_KEY_ENCRYPTION_KEY` (Fernet key)
   - `APP_DOMAIN`, `API_DOMAIN`, `PUBLIC_BASE_URL` (`https://...`), `CORS_ORIGINS=https://${APP_DOMAIN}`
   - `TRUSTED_PROXY_IPS` (reverse-proxy IPs/CIDRs trusted for `X-Forwarded-For` / `X-Real-IP`; `docker-compose.yml` defaults to `172.16.0.0/12` for Caddy on the Docker bridge pool — narrow to your exact proxy IP/subnet via `docker network inspect`; never `*`)
   - `OAUTH_ALLOWED_REDIRECT_URIS` (exact comma-separated redirect URLs of external MCP/ChatGPT clients; empty blocks them all)
   - `APPS_MCP_API_KEY` (optional; unset disables service-key access; `>= 32` chars when set)
2. Run database migrations explicitly (never at container start):
   ```bash
   docker run --rm --env-file .env <backend-image> alembic upgrade head
   ```
   *(For existing Prisma-migrated databases, use `alembic stamp 0002_origin_main_catchup` and encrypt plaintext `UserApiKeys` with `python -m scripts.encrypt_user_api_keys` dry-run then `--apply`.)*
3. Start Redis, the FastAPI backend, the Next.js web app, and Caddy:
   ```bash
   docker compose up -d redis backend web caddy
   ```
   The `worker` service is under `profiles: ["worker"]` and disabled by default until a real external notification sender is configured.

Legacy Node/Fastify (`src/` and `Dockerfile.backend`) stays in the repository for rollback reference; see `docs/RUNBOOK.md` for known rollback incompatibilities (encrypted `UserApiKeys`, Android `{idToken}` Google sign-in, and removed security controls).

---

## Project Structure

```text
SteadyAI/
├── backend_py/               # Primary FastAPI backend, MCP/OAuth server & worker
│   ├── alembic/              # Alembic schema migrations (0001_baseline, 0002_origin_main_catchup)
│   ├── app/                  # Routers, services, SQLAlchemy models, MCP/OAuth, worker
│   ├── scripts/              # Operational scripts (create_admin, encrypt_user_api_keys)
│   ├── tests/                # Unit, API, concurrency & Node golden contract tests
│   ├── tools/                # Schema comparator, fixture recorder, diff_servers
│   └── Dockerfile            # Multi-stage FastAPI container image
├── docs/
│   ├── DIVERGENCES.md        # Tracked intentional divergences from legacy Node
│   └── RUNBOOK.md            # Cutover, encryption, Alembic stamp & rollback guide
├── deploy/caddy/Caddyfile    # Reverse-proxy & TLS configuration
├── frontend/
│   ├── web/                  # Next.js 15 web portal
│   ├── mobile/               # React Native / Expo app
│   └── android/              # Native Android shell
├── prisma/                   # Legacy Prisma schema & migrations (kept for reference)
├── src/                      # Legacy Node/Fastify backend (kept for rollback)
├── refactoragent/            # Unrelated clinical project (not part of SteadyAI runtime)
├── .env.production.example   # Production environment template
├── docker-compose.yml        # FastAPI, Redis, web, Caddy & optional worker profile
├── Dockerfile.backend        # Legacy Node Dockerfile (rollback reference)
└── Dockerfile.web            # Next.js web Dockerfile
```

---

## Testing & Verification

```bash
cd backend_py
uv run ruff check .
uv run mypy --strict app scripts tools
uv run alembic check
uv run pytest -q -rs
uv run pytest -q -rs tests/golden/test_contract.py --contract-day-offset=0
uv run python -m tools.compare_schema
# 113 mounted routes classified in test_auth_matrix.py (109 probed by diff_servers; 4 Python-only)
uv run python -m tools.diff_servers --include-error-text
```

```bash
cd frontend/web
npx tsc --noEmit
```

---

## Health & AI Safety

- **Non-Diagnostic:** SteadyAI supports lifestyle habit formation and preventive nutrition tracking. It does not diagnose conditions or prescribe treatments.
- **Clinical Safety Guardrails:** Acute, urgent, pregnancy, medication, or self-harm queries in `POST /api/assistant/message` are routed to a supportive safe-care reply advising licensed medical care without creating coach tickets or invoking LLMs.
- **Human-in-the-Loop:** Coaches review member check-ins and reports through dedicated triage queues.
- **Privacy-First MCP Layer:** Every MCP tool derives user identity exclusively from the authenticated session token (never from tool arguments), and per-user LLM API keys enforce strict BYOK isolation.

---

## Disclaimer

This platform is intended for preventive health awareness, habit consistency, and demonstration purposes. It is not a substitute for professional medical advice, clinical diagnosis, or medical treatment. Always consult qualified healthcare professionals for medical conditions.
