# Golden Contract Tests

This directory holds recorded HTTP request/response snapshots captured from the hardened Node/Fastify backend (`node-hardened`) alongside the contract replay harness for the FastAPI port.

## Directory Layout

- `node/*.json` — Fixtures captured by `backend_py/tools/record_node_fixtures.py` against `VERIFY_DATABASE_URL` loaded with `backend_py/tests/seed.sql`.
- `allowed_diffs.json` — Explicit allowlist of documented differences between Node and Python, keyed by `"METHOD /route"`. Every entry references an item in `docs/DIVERGENCES.md`.
- `test_contract.py` — Pytest suite replaying each fixture group against the FastAPI ASGI app on `TEST_DATABASE_URL`.

## Anchor Date & Time Handling

- `backend_py/tests/seed.sql` uses fixed UUIDs and fixed timestamps anchored to UTC calendar date `2026-12-07` (`ANCHOR_UTC_DATE`), including `deactivated_1` (`deactivatedAt` set) alongside deleted-user token `deleted_1` for `125`–`128` (`auth_deactivated`), isolated throwaway users (`c2a_pw_1`, `c2a_nopw_1`, `c2a_del_1`, `c2a_ci_1`) plus inactive challenge/check-in data for `129`–`244` (`c2a_challenge_join`, `c2a_checkins`, `c2a_user_settings`, `c2a_user_password`, `c2a_user_delete`), and dedicated store user `c2b_1` with an inactive product (`90000000-0000-4000-8000-000000000003`), cart/wishlist rows, grouped `Purchase` rows, standalone `Purchase`, and legacy `StoreOrder` + `StoreOrderItem` rows for `245`–`339` (`c2b_store_product_detail`, `c2b_store_cart`, `c2b_store_wishlist`, `c2b_store_orders`, `c2b_store_checkout`, `c2b_store_checkout_bounds`).
- Neither Node nor Python mocks or freezes system clocks during fixture recording or contract replay.
- Instead, `backend_py/tests/seed_loader.py` truncates the 39 domain tables, loads `seed.sql`, and shifts all seeded timestamps and `@db.Date` columns (including `DailyWellnessCheckIn`, `CartItem`, `WishlistItem`, `Purchase`, and `StoreOrder`) by `(current_utc_date - ANCHOR_UTC_DATE)` days before each route group executes.
- During comparison, `id`, `createdAt`, `updatedAt`, and `generatedAt` are ignored globally, signed JWT strings (`token`) are compared by decoded claim fields, route-scoped dynamic UUID paths (`POST /api/store/checkout` `orderId` and `items[*].orderId`) are validated as UUIDs while seeded `orderId` values remain strictly compared, static full ISO timestamps echoed verbatim from `requestBody` (outside `dateSensitiveFields`) are compared without day-offset shifting, and date-sensitive fields recorded relative to `recordedUtcDate` are normalized to the replay UTC date offset.
- Use `--contract-day-offset=N` (test-only pytest option in `tests/conftest.py`) to replay the contract suite shifted by `N` days across month/year boundaries.
