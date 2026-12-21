# 02: Server-Side Session Revocation, Idempotent Logout & JWT Config Hardening

**What to build:** Add server-side session revocation via a per-user `session_version` stored in PostgreSQL and embedded in session JWTs, make `POST /api/auth/logout` increment `session_version` (when a valid session token is present) and always clear the session cookie even if the cookie is expired or invalid, reduce default `JWT_EXPIRE_DAYS` to 14, and enforce a minimum length of 32 characters for `JWT_SECRET`.

**Blocked by:** 01: OIDC ID-Token Verification, PKCE (S256), Callback Hardening & Redirect Cleanup

**Status:** ready-for-agent

- [ ] A new Alembic migration adds `users.session_version` (`INTEGER NOT NULL DEFAULT 1`) matching the SQLAlchemy `User` model, and the Alembic schema drift guard passes.
- [ ] Issued session JWTs include `ver` (the user's current `session_version`) and `iat`, and cookie authentication rejects any token with a missing, non-integer, or mismatched `ver` claim with HTTP 401 (both regular user routes and cookie break-glass admin routes).
- [ ] `POST /api/auth/logout` no longer fails with HTTP 401 on missing, expired, invalid, or unapproved cookies: it always clears the `session` cookie with matched attributes and returns HTTP 200 `{"ok": true}`.
- [ ] When `POST /api/auth/logout` receives a valid session JWT whose `ver` matches the user's current `session_version`, it increments `users.session_version` in PostgreSQL so that any copy of the previous JWT is immediately rejected with HTTP 401 on subsequent requests.
- [ ] Settings validation rejects `JWT_SECRET` values shorter than 32 characters (after stripping whitespace), and default `JWT_EXPIRE_DAYS` is 14.
- [ ] Backend tests cover `session_version` issuance, post-logout replay rejection, missing/mismatched `ver` rejection, idempotent logout on expired/invalid/missing cookies, `JWT_SECRET` length validation, and the Alembic migration drift guard.
