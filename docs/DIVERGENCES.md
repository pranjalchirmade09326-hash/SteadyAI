# Intentional Divergences from the Legacy Node Backend

Tracked allowlist of intentional differences between the hardened Python/FastAPI backend and the legacy Node/Fastify implementation (`src/`), corresponding to Section 4.4 of the implementation plan.

- **8. `/auth/google/callback` workspace creation and contract (`POST /api/auth/google/callback`):**
  Creates a personal `Workspace` and `WorkspaceMember(MEMBER)` on first Google login, embeds `role` and `workspaceId` in the issued JWT, accepts both web `{ code, redirectUri }` and Android `{ idToken }`, enforces `aud == GOOGLE_CLIENT_ID`, and requires `email_verified` to be boolean `True` or string `"true"`.
- **10. Phase 0/Phase 3 security and RBAC enforcement:**
  - `POST /api/auth/login` rejects omitted or empty passwords with `400` and always runs `scrypt` verification against a dummy hash for unknown users or users without `passwordHash` (F1).
  - `POST /api/auth/register` ignores any client-supplied `role` and always provisions `MEMBER` (F2), enforcing a minimum 8-character password and atomic user + workspace creation.
  - Hardcoded JWT fallback secrets (`F3`) and un-gated `x-test-user-*` dev auth headers (`F4`) are removed; production requires `JWT_SECRET` (>= 32 chars), `DATABASE_URL`, `REDIS_URL`, and `API_KEY_ENCRYPTION_KEY`, and CORS uses an explicit origin allowlist (`F8`).
  - `POST /api/onboarding` requires authentication by default; anonymous UUID onboarding stays disabled behind `ALLOW_ANON_ONBOARDING=false`.
  - `GET/POST /api/user/api-keys` encrypts per-user Gemini/Groq keys at rest with Fernet (`API_KEY_ENCRYPTION_KEY`) and returns only masked trailing suffixes (`F9`).
  - `GET /api/admin/agentops/runs` enforces `ADMIN` access via shared `require_role("ADMIN")` (returning standard `403 { error, message }`) rather than the legacy ad-hoc `WorkspaceMember` query.
  - Added `POST /api/admin/users/{id}/role` (`ADMIN`-only) to support admin-only role promotion (`Q17`).
- **17. Admin coach-assignment lifecycle endpoints (`POST /api/admin/coach-assignments`, `DELETE /api/admin/coach-assignments`):**
  New `ADMIN`-only endpoints closing finding `F13` (missing in Node `src/`): `POST /api/admin/coach-assignments` validates user existence (`404`) and strict `COACH` / `MEMBER` roles (`400`) before upserting `CoachAssignment` as `ACTIVE`, and `DELETE /api/admin/coach-assignments` transitions an existing assignment to `INACTIVE`.
