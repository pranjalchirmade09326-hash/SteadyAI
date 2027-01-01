# SteadyAI Cutover Runbook (Node/Fastify → Python/FastAPI)

Operational runbook for switching an environment from the legacy Node/Fastify backend (`src/`) to the Python/FastAPI backend (`backend_py/`). Legacy Node source and `Dockerfile.backend` stay in the repository until rollback is no longer needed.

> **Important:** Database migrations and data scripts do **not** run automatically at container startup. Run every step below explicitly before shifting traffic.

---

## 1. Prerequisites & Required Production Environment

Copy `.env.production.example` to `.env` and populate real values before starting containers (never commit `.env`):

| Variable | Requirement | Purpose |
| :--- | :--- | :--- |
| `APP_ENV` | `production` | Enables fail-fast validation, Redis-backed rate limits/OAuth, and production safety guards |
| `DATABASE_URL` | Non-empty PostgreSQL URL | App runtime connection (`DB_POOLER=true` for PgBouncer / Neon `-pooler`) |
| `DB_POOLER` | `true` / `false` | Set `true` for PgBouncer / Neon `-pooler` (disables asyncpg prepared-statement caches) |
| `DIRECT_URL` | Non-empty PostgreSQL URL | Used by Alembic migrations (`alembic upgrade head`, `stamp`, `check`) |
| `WEB_CONCURRENCY` | Integer (default `2`) | Gunicorn Uvicorn worker count (safe multi-worker state lives in Redis) |
| `REDIS_URL` | `redis://` or `rediss://` | Required in production for `slowapi` rate limiting and `RedisOAuthStateStore` (Redis 6.2+ with `GETDEL`) |
| `JWT_SECRET` | `>= 32` chars | Signing/verifying bearer JWTs (rotating forces all active sessions to re-login) |
| `API_KEY_ENCRYPTION_KEY` | Valid Fernet key | Encrypting/decrypting `UserApiKeys` at rest |
| `PUBLIC_BASE_URL` | `https://...` origin | Public API base URL used for OAuth metadata, redirects, and `Secure` cookies |
| `APP_DOMAIN` / `API_DOMAIN` | Hostnames | Used by Caddy TLS and default `CORS_ORIGINS=https://${APP_DOMAIN}` |
| `CORS_ORIGINS` | Comma-separated origins | Explicit browser origins allowed cross-origin (no wildcards) |
| `ALLOW_DEV_AUTH` | `false` | Must stay disabled in production |
| `ALLOW_ANON_ONBOARDING` | `false` | Must stay disabled in production |
| `PAYMENTS_ENABLED` | `false` | Keep `false` until real payment verification is integrated |
| `APPS_MCP_API_KEY` | Empty or `>= 32` chars | Unset disables service-key access; minimum length enforced because its holder can act as any user |
| `OAUTH_ALLOWED_REDIRECT_URIS` | Comma-separated exact URLs | Required before go-live if external MCP/ChatGPT OAuth clients are used; empty rejects all external redirects |
| `TRUSTED_PROXY_IPS` | Comma-separated IPs/CIDRs | Reverse-proxy peers trusted for `X-Forwarded-For` / `X-Real-IP` (`docker-compose.yml` defaults to `172.16.0.0/12` for Caddy on the default Docker bridge pool; narrow to Caddy's IP/subnet via `docker network inspect`, never `*`; standalone app default is empty, ignoring forwarded headers) |
| `NOTIFICATION_DISPATCHER` | Real adapter (or unset) | Production refuses to mark console/in-app rows `SENT` and refuses to start the reminder worker without a real sender |

Generate secrets safely (do not paste them into logs or commits):

```bash
openssl rand -hex 32
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

---

## 2. Database Backup & Migration Path

Take a full PostgreSQL backup (snapshot / `pg_dump`) **before** running any command below.

### Case A: Fresh Empty Database
Run Alembic migrations to head from `backend_py/`:

```bash
cd backend_py
alembic upgrade head
alembic check
```

With Docker:

```bash
docker run --rm --env-file .env <backend-image> alembic upgrade head
```

### Case B: Existing Prisma-Migrated Database (at `20261211150000` or later matching schema)
Do **not** run `alembic upgrade head` against a database whose tables were already created by Prisma. Stamp the revision and verify zero drift:

```bash
cd backend_py
alembic stamp 0002_origin_main_catchup
alembic current    # Expect: 0002_origin_main_catchup (head)
alembic check      # Expect: No new upgrade operations detected.
```

> Verified on `steadyai_verify` (Prisma-migrated through `20261211150000`): stamped cleanly from `0001_baseline` to `0002_origin_main_catchup`, `alembic check` reported `No new upgrade operations detected.`, and `python -m tools.compare_schema` matched all 39 tables, 452 columns, 26 enums, 39 PKs, 22 unique indexes, 37 indexes, and 54 foreign keys with `0` differences.

### Case C: Pre-`0.8` Existing Database (before squashed baseline `20261205000000_baseline`)
1. Confirm there are no orphaned posts:
   ```sql
   SELECT count(*) FROM "Post" WHERE "groupId" IS NULL;
   ```
   Backfill or clean any non-zero rows first.
2. Mark the squashed Prisma baseline applied:
   ```bash
   npx prisma migrate resolve --applied 20261205000000_baseline
   ```
3. Review and apply any delta migrations through `20261211150000`, verify `npx prisma migrate diff --exit-code` reports zero drift, then run Case B (`alembic stamp 0002_origin_main_catchup` and `alembic check`).

---

## 3. Encrypt Legacy Plaintext `UserApiKeys`

Legacy Node stores `UserApiKeys.geminiApiKey` and `UserApiKeys.groqApiKey` in plaintext. FastAPI requires Fernet ciphertext encrypted with `API_KEY_ENCRYPTION_KEY`.

1. **Dry run first (default; writes nothing and prints no key values):**
   ```bash
   cd backend_py
   python -m scripts.encrypt_user_api_keys
   ```
2. **Review counts** (`scanned_rows`, `updated_rows`, `encrypted_fields`, `already_encrypted_fields`). If a row contains a Fernet token encrypted with a different key, the script aborts atomically before writing.
3. **Apply in a single transaction:**
   ```bash
   python -m scripts.encrypt_user_api_keys --apply
   ```
4. **Verify idempotency (second run reports `updated_rows=0`, `encrypted_fields=0`):**
   ```bash
   python -m scripts.encrypt_user_api_keys --apply
   ```

*(Run against the target DB right before cutover, and keep a pre-migration DB backup if rollback to Node might still be required. The `scripts/` package is included in `backend_py/Dockerfile`, so the same commands also run inside the built container via `docker run --rm --env-file .env <backend-image> python -m scripts.encrypt_user_api_keys [--apply]`.)*

---

## 4. Deploy Backend, Redis, and Optional Worker

1. Ensure Redis 6.2+ (`redis:7-alpine` in `docker-compose.yml`) is healthy and reachable via `REDIS_URL`.
2. Build and start the FastAPI backend + web + Caddy stack:
   ```bash
   docker compose up -d redis backend web caddy
   ```
   The backend listens on port `3000` behind Caddy (`{$API_DOMAIN}`) with `--forwarded-allow-ips` set from `TRUSTED_PROXY_IPS` (defaulting to `172.16.0.0/12` in `docker-compose.yml` so Caddy traffic does not collapse all clients into one rate-limit bucket; narrow to the exact Caddy container IP or Docker bridge subnet from `docker network inspect` when hardening further). `postgres` and `redis` ports bind to `127.0.0.1` only.
3. **Reminder worker is disabled by default** (behind Compose profile `worker`) because no real external email/push/SMS sender is wired yet. In `APP_ENV=production`, `python -m app.worker` refuses to start unless a real sender is configured (console/in-app senders never record rows as `SENT` in production). Once a real sender is deployed, start a single replica with:
   ```bash
   docker compose --profile worker up -d worker
   ```
   Or invoke a single tick via cron:
   ```bash
   python -m app.worker --once --batch-size 100
   ```

---

## 5. Smoke Checks After Traffic Switch

- `GET /api/health` → `200 OK`
- Web login (`POST /api/auth/login`), `/api/auth/me`, dashboard load
- Android Google sign-in (`POST /api/auth/google/callback` with `{ idToken }`) and Health Connect sync
- One controlled real-key LLM smoke test (`POST /api/agents/respond`, `POST /api/educator`, `POST /api/assistant/message`, `POST /api/nutrition/ingest`)
- Rate-limit check (`429` after threshold per client IP / user, verifying distinct client IPs behind Caddy)
- OAuth metadata check (`GET /.well-known/oauth-protected-resource` returns `https://` URLs; login cookies carry `Secure`)
- Confirm zero secret/token leakage in application and proxy logs

---

## 6. Rollback Plan & What Breaks on Rollback to Node

To roll back to the legacy Node backend while `Dockerfile.backend` and `src/` remain in the repo:

1. Point the `backend` image/build back to `Dockerfile.backend` (legacy Node image) and restart `backend` (and stop `worker` if started).
2. Confirm `GET /api/health` returns `200`.

**Known incompatibilities / breakage when rolling back to legacy Node after cutover:**

1. **Encrypted `UserApiKeys` become unreadable to Node:** Any `geminiApiKey` / `groqApiKey` encrypted by `scripts/encrypt_user_api_keys.py` (or saved via FastAPI `POST /api/user/api-keys`) is Fernet ciphertext. Node reads those strings as literal API keys and sends invalid tokens to Gemini/Groq (failing BYOK requests) unless decrypted back from backup or cleared by users.
2. **Android Google sign-in (`{ idToken }`) breaks:** Legacy Node `POST /api/auth/google/callback` only accepts `{ code, redirectUri }`; Android stops signing in until FastAPI is restored.
3. **Android community reaction removal breaks:** `DELETE /api/community/posts/{postId}/reactions` does not exist in legacy Node.
4. **JWT rotation forces re-login:** If `JWT_SECRET` was changed at cutover, rolling back to a different secret invalidates all sessions issued by FastAPI (and keeping the new secret matches FastAPI sessions only if both share it).
5. **Security & parity regressions restored by Node:** Rolling back re-exposes the legacy Node gaps fixed in FastAPI — no rate limiting on LLM/password/OAuth routes, no strict BYOK isolation, no clinical safety guardrail (`Q7`), non-atomic store cart/checkout concurrency, no `User.deactivatedAt` check in MCP/OAuth/reply events, XSS/CSRF/open-redirect weaknesses on `/oauth/*`, and no reminder worker.
6. **Database table `alembic_version`:** Prisma ignores `alembic_version` (harmless for Node runtime), though you should keep `prisma/migrations` in sync if any new schema changes are added after rollback.
7. **Notification inbox logs:** Any rows written by FastAPI with `dedupeKey` format `DAILY_CHECK_IN_REMINDER:...` / `WEEKLY_REFLECTION:...` remain valid rows in `"NotificationDispatchLog"` and readable by Node.
