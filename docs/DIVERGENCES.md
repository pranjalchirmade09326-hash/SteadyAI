# Intentional Divergences from the Legacy Node Backend

Tracked allowlist of intentional differences between the hardened Python/FastAPI backend and the legacy Node/Fastify implementation (`src/`), corresponding to Section 4.4 of the implementation plan.

- **1. Community feed cursor filter (`GET /api/community/feed`):**
  Node's Prisma `where` object placed a second `OR` key for cursor pagination that overwrote the `{ challengeId }, { challengeId: null }` `OR` filter on page 2+. Python combines both conditions with `and_(or_(challengeId == active, challengeId IS NULL), or_(cursor))` so posts from other challenges never leak onto paginated pages.
- **2. Extended micronutrients persisted on `NutritionItem` (`POST /api/nutrition/ingest`):**
  Node's `toItemCreateInput` dropped `fiberG`, `sodiumMg`, `sugarG`, and `saturatedFatG` returned by the nutrition estimation prompt (`nutrition-v2`). Python persists all four micronutrient columns on `NutritionItem`.
- **5. `NotificationType.COACH_FEEDBACK` enum matching (`GET /api/member/dashboard`, `GET /api/member/coach-feedback`):**
  Python matches both the native `NotificationType.COACH_FEEDBACK` enum column and legacy `payload->>'type' = 'COACH_FEEDBACK'` rows on dispatched coach notifications.
- **8. `/auth/google/callback` workspace creation and contract (`POST /api/auth/google/callback`):**
  Creates a personal `Workspace` and `WorkspaceMember(MEMBER)` on first Google login, embeds `role` and `workspaceId` in the issued JWT, accepts both web `{ code, redirectUri }` and Android `{ idToken }`, enforces `aud == GOOGLE_CLIENT_ID`, and requires `email_verified` to be boolean `True` or string `"true"`.
- **9. Gemini API key sent in header (`app/services/nutrition_ai.py`):**
  Python sends `x-goog-api-key` in request headers to `generativelanguage.googleapis.com` instead of placing `?key=...` in the URL query string (avoiding key leakage in HTTP/proxy logs).
- **10. Phase 0/Phase 3 security and RBAC enforcement:**
  - `POST /api/auth/login` rejects omitted or empty passwords with `400` and always runs `scrypt` verification against a dummy hash for unknown users or users without `passwordHash` (F1).
  - `POST /api/auth/register` ignores any client-supplied `role` and always provisions `MEMBER` (F2), enforcing a minimum 8-character password and atomic user + workspace creation.
  - Hardcoded JWT fallback secrets (`F3`) and un-gated `x-test-user-*` dev auth headers (`F4`) are removed; production requires `JWT_SECRET` (>= 32 chars), `DATABASE_URL`, `REDIS_URL`, and `API_KEY_ENCRYPTION_KEY`, and CORS uses an explicit origin allowlist (`F8`).
  - `POST /api/onboarding` requires authentication by default; anonymous UUID onboarding stays disabled behind `ALLOW_ANON_ONBOARDING=false`.
  - `GET/POST /api/user/api-keys` encrypts per-user Gemini/Groq keys at rest with Fernet (`API_KEY_ENCRYPTION_KEY`) and returns only masked trailing suffixes (`F9`).
  - `GET /api/admin/agentops/runs` enforces `ADMIN` access via shared `require_role("ADMIN")` (returning standard `403 { error, message }`) rather than the legacy ad-hoc `WorkspaceMember` query.
  - Added `POST /api/admin/users/{id}/role` (`ADMIN`-only) to support admin-only role promotion (`Q17`).
- **11. Bounded history & date cutoff on coach member reports (`GET /api/coach/members/{id}/reports`):**
  Adds optional `limit` (clamped `1..500`, default `200`) and `from` ISO date/timestamp cutoff (default `now - 90 days`) query parameters so coach report payloads stay bounded even for high-history members; also returns `404` explicitly when an `ADMIN` requests a non-existent member ID.
- **12. Honest payment status on store coach-feedback purchase (`POST /api/store/coach-feedback`):**
  Creates the `Purchase` record with `PurchaseStatus.PENDING` by default when `PAYMENTS_ENABLED=false` (and `PurchaseStatus.PAID` only when `PAYMENTS_ENABLED=true`) rather than marking unpaid requests as `PAID` without payment verification (`F14`).
- **13. Workout-history streak helper (`GET /api/workouts/history`):**
  Replaced the legacy ad-hoc Node date-loop with the shared `current_streak` helper in `app/core/timeutil.py` (fixing F21 off-by-one/gap handling consistently across workout history and member dashboard).
- **14. Meal `imageUrls` SSRF allowlist & DNS pinning (`F27`, `app/services/nutrition_ai.py`):**
  Accepts only HTTPS URLs without credentials or path traversal matching the configured Supabase public bucket prefix (`{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_STORAGE_BUCKET}/...`) or hosts explicitly listed in `IMAGE_URL_ALLOWED_HOSTS` (with DNS resolution, IPv6-mapped IPv4 unwrapping, strict `is_global` verification, pinned-IP SNI connection, `follow_redirects=False`, 10 MB size cap, and 10 s timeout).
- **17. Admin coach-assignment lifecycle endpoints (`POST /api/admin/coach-assignments`, `DELETE /api/admin/coach-assignments`):**
  New `ADMIN`-only endpoints closing finding `F13` (missing in Node `src/`): `POST /api/admin/coach-assignments` validates user existence (`404`) and strict `COACH` / `MEMBER` roles (`400`) before upserting `CoachAssignment` as `ACTIVE`, and `DELETE /api/admin/coach-assignments` transitions an existing assignment to `INACTIVE`.
- **18. Masked API key suffix format (`GET /api/user/api-keys`):**
  Node's `maskKey` exposes both the first 4 and last 4 characters (`AIza••••••••••••1234`), whereas Python masks everything except the trailing 4 characters (`••••••••••••1234`, or `••••••••` when length `<= 8`). Verified `frontend/web/src/features/settings/components/ApiKeysCard.tsx` renders `geminiApiKeyMasked`/`groqApiKeyMasked` as opaque display text with no prefix parsing, so no client adjustment is needed.
- **19. Admin AgentOps `null` output handling (`GET /api/admin/agentops/runs`):**
  Node checks `typeof run.output === 'object'`, which evaluates to `'Summary available'` even when `run.output` is `null`; Python checks `isinstance(run.output, (dict, list))` and preserves `null` when `run.output` is `None`.
- **20. Registration single transaction and Google email lowercasing (`POST /api/auth/register`, `POST /api/auth/google/callback`):**
  Python wraps `User`, `Workspace`, and `WorkspaceMember` creation inside a single database transaction (rolling back atomically on error/conflict) rather than separate sequential writes, and normalizes Google account emails to lowercase (`email.strip().lower()`) before user lookup and creation.
- **21. Community reaction deletion endpoint (`DELETE /api/community/posts/{postId}/reactions`, Q14):**
  Implemented `DELETE /api/community/posts/{postId}/reactions` (`204 No Content`) expected by the Android client (`ApiService.kt`) and deferred to Python in Step 0A/Q14 (not present in legacy Node `src/routes/community.ts`). Enforces active community membership (`403`), post existence (`404`), same community group membership (`403`), and deletes only the caller's reaction.
- **22. Decimal fields serialized as JSON numbers per Plan Rule R3 (`GET /api/nutrition/entries`, `GET/POST /api/nutrition/goals`, `GET /api/member/dashboard`, `GET /api/coach/members/{id}/reports`):**
  Node endpoints returning raw Prisma models (`nutrition/entries`, `nutrition/goals`, `HealthRecord`) serialize SQL `Decimal` (`Numeric`) fields as JSON strings (e.g., `"48"`, `"0.92"`, `"20"`), whereas Python serializes `Decimal` values as JSON numbers (`48`, `0.92`, `20`) consistently across all routers per Section 4.3 Rule R3. Checked all recorded fixtures and audited client consumers (`frontend/web/src/lib/api/types.ts`, `frontend/web/src/features/nutrition/components/DailySummary.tsx`, `frontend/web/src/features/nutrition/components/RecentEntries.tsx`, `frontend/web/src/features/dashboard/components/NutritionStatusCard.tsx`, `frontend/web/src/app/(platform)/dashboard/page.tsx`, `frontend/web/src/app/(platform)/app/page.tsx`, `frontend/web/src/app/(platform)/coach/members/[id]/reports/page.tsx` where line 20 declares `healthRecords[].value: number`, `frontend/mobile/src/services/api.ts`, `frontend/mobile/src/app/nutrition.tsx`, and `frontend/android/core/network/src/main/java/com/steadyai/core/network/api/ApiService.kt`): none rely on string formatting or string operations, web/mobile declare `number`/`number | null` with numeric `+`/`Math.round(...)` math, and Android does not call these routes.
