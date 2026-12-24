# Golden Contract Tests

This directory holds recorded HTTP request/response snapshots captured from the hardened Node/Fastify backend (`node-hardened`) alongside the contract replay harness for the FastAPI port.

## Directory Layout

- `node/*.json` — Fixtures captured by `backend_py/tools/record_node_fixtures.py` against `VERIFY_DATABASE_URL` loaded with `backend_py/tests/seed.sql`.
- `allowed_diffs.json` — Explicit allowlist of documented differences between Node and Python, keyed by `"METHOD /route"`. Every entry references an item in `docs/DIVERGENCES.md`.
- `test_contract.py` — Pytest suite replaying each fixture group against the FastAPI ASGI app on `TEST_DATABASE_URL`.

## Anchor Date & Time Handling

- `backend_py/tests/seed.sql` uses fixed UUIDs and fixed timestamps anchored to UTC calendar date `2026-12-07` (`ANCHOR_UTC_DATE`), including `deactivated_1` (`deactivatedAt` set) alongside deleted-user token `deleted_1` for `125`–`128` (`auth_deactivated`) and isolated throwaway users (`c2a_pw_1`, `c2a_nopw_1`, `c2a_del_1`, `c2a_ci_1`) plus inactive challenge/check-in data for `129`–`244` (`c2a_challenge_join`, `c2a_checkins`, `c2a_user_settings`, `c2a_user_password`, `c2a_user_delete`).
- Neither Node nor Python mocks or freezes system clocks during fixture recording or contract replay.
- Instead, `backend_py/tests/seed_loader.py` truncates the 39 domain tables, loads `seed.sql`, and shifts all seeded timestamps and `@db.Date` columns (including `DailyWellnessCheckIn`) by `(current_utc_date - ANCHOR_UTC_DATE)` days before each route group executes.
- During comparison, `id`, `createdAt`, `updatedAt`, and `generatedAt` are ignored globally, signed JWT strings (`token`) are compared by decoded claim fields, and date-sensitive fields recorded relative to `recordedUtcDate` are normalized to the replay UTC date offset.
