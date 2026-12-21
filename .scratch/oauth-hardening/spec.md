# Spec: Google OAuth & Session Hardening

**Triage label:** `ready-for-agent`

## Problem Statement

RC-Markt Scout authenticates invited users via Google SSO and maintains sessions with a 30-day JWT cookie. A security and architecture audit identified concrete hardening gaps in the current flow:

1. The login flow uses bare OAuth 2.0 with the legacy v2 userinfo endpoint, ignores Google's OIDC ID token (no JWKS signature or `iss`/`aud`/`exp`/`nonce` verification), does not use PKCE (`S256`), and never checks `email_verified`.
2. Logout only clears the browser cookie; there is no server-side session revocation, so a stolen session JWT remains valid for up to 30 days even after the user logs out. Additionally, calling logout with an expired or invalid cookie returns HTTP 401 instead of clearing the cookie.
3. Retired standalone Admin Console redirect plumbing (`ADMIN_URL` defaulting to `http://localhost:4300` and the `oauth_return` cookie) remains active in production, allowing unintended post-login redirects.
4. Network timeouts, malformed Google responses, or database email uniqueness collisions during the OAuth callback raise unhandled HTTP 500 errors instead of failing closed to the login error state.
5. Unapproved-user redirects leak the user's email address in the login URL query string and render untrusted query text directly in the login warning banner.
6. `JWT_SECRET` validation checks only for non-empty strings rather than enforcing a minimum secret length.

## Solution

Harden the existing Google OAuth and session implementation directly in-place using the project's existing libraries (no new runtime dependencies):

1. Upgrade Google login and callback to standard OpenID Connect Authorization Code Flow with PKCE (`S256`) and `nonce`, verifying Google's `id_token` via Google's cached JWKS (`iss`, `aud`, `exp`, `nonce`, `sub`, `email`, `email_verified === true`) and removing the extra v2 userinfo HTTP call.
2. Remove the retired `ADMIN_URL` / `oauth_return` redirect mechanism so all post-login redirects target `FRONTEND_URL` exclusively, and fail closed to `/login?error=denied` on any Google network, token, verification, or database conflict error.
3. Remove the `email` query parameter from the unapproved-user redirect and login warning banner while keeping clear feedback for unapproved accounts within the Aurora Dark design system.
4. Add server-side session revocation via a per-user `session_version` column checked on every cookie-authenticated request, make logout idempotently increment `session_version` (when a valid token is present) and always clear the session cookie, shorten the default JWT lifetime to 14 days, and require at least 32 characters for `JWT_SECRET`.

## Operating Envelope

- **Supported environment & configs:** Python 3.12+ FastAPI backend with PostgreSQL 16 (Alembic migrations at startup) and React 19 / Vite 8 PWA behind Traefik HTTPS (`COOKIE_SECURE=true`, host-only cookies in production; `COOKIE_SECURE=false` in local dev). Single-replica deployment with existing `httpx`, `PyJWT`, and `cryptography` dependencies.
- **State ownership & concurrency:** PostgreSQL owns user accounts (`users.google_id`, `users.is_approved`, `users.session_version`); short-lived OAuth handshake state (`oauth_state`, `oauth_verifier`, `oauth_nonce`) is owned by `HttpOnly` `SameSite=Lax` browser cookies (300 s TTL); Google JWKS keys are cached in-process with bounded size and cooldown throttling.
- **Unsupported inputs:** Any OAuth callback missing or failing state/nonce/verifier checks, returning an invalid or unverified-email `id_token`, hitting a Google network/JWKS failure, or tripping a DB uniqueness error fails closed by clearing all OAuth cookies and redirecting to `/login?error=denied` without issuing a session; any session JWT missing or mismatching `ver` is rejected with HTTP 401; any `JWT_SECRET` shorter than 32 characters fails startup validation. Acceptance check: callback with `email_verified: false` in a validly signed Google ID token clears OAuth cookies, does not create or approve a session, and redirects to `/login?error=denied`.

## User Stories

1. As an invited user, I want my Google login to use PKCE (`S256`) and verified OpenID Connect ID tokens, so that authorization code interception and forged identity tokens cannot compromise my account.
2. As the project owner, I want only Google accounts with `email_verified === true` to be accepted during login, so that unverified email addresses cannot register or trigger account updates.
3. As an invited user, I want temporary Google network errors, timeouts, or token verification failures to redirect cleanly to the login error screen instead of showing an HTTP 500 error.
4. As the project owner, I want retired standalone admin redirect targets (`ADMIN_URL` / `return_to`) removed, so that production logins can never redirect to `http://localhost:4300` or any origin other than the PWA frontend.
5. As an unapproved user, I want to see a clear "not approved" notice on the login page without my email address being exposed in the browser URL, history, or server logs.
6. As the project owner, I want the login page to never render arbitrary text from URL query parameters inside the warning banner, so that crafted links cannot spoof messages to users.
7. As an invited user, I want logging out to immediately invalidate my previous session token on the server, so that a stolen or copied session cookie cannot be reused after I log out.
8. As an invited user whose session cookie has expired or been revoked, I want calling logout to still succeed and clear the stale cookie from my browser cleanly.
9. As the project owner, I want existing tokens without a valid `session_version` claim to be rejected automatically, so that session revocation cannot be bypassed by legacy tokens.
10. As the project owner, I want the default session lifetime reduced to 14 days and weak `JWT_SECRET` values (< 32 characters) rejected at startup, so that configuration mistakes are caught immediately.
11. As an operator using Cockpit Dual-Auth, I want admin RS256/JWKS authentication and Approval Whitelist enforcement to remain completely unaffected by the user OAuth and session hardening.

## Implementation Decisions

- **OIDC & PKCE in the auth API module:**
  - Generate cryptographically random `state`, `nonce`, and PKCE `code_verifier` (32 bytes URL-safe) on login initiation; send `code_challenge` (`S256`), `code_challenge_method=S256`, and `nonce` to Google's authorization endpoint.
  - Store `oauth_state`, `oauth_verifier`, and `oauth_nonce` in `HttpOnly`, `SameSite=Lax`, `Secure` (per `COOKIE_SECURE`) cookies with 300 s TTL and clear all three on every callback exit path.
  - Pass `code_verifier` in the token exchange request to Google's token endpoint and read `id_token` from the response (removing the v2 userinfo HTTP call).
  - Verify `id_token` signatures against Google's OIDC JWKS endpoint (`https://www.googleapis.com/oauth2/v3/certs`) using an async in-process JWKS cache with timeout, size cap, TTL, and unknown-kid cooldown (following the established cockpit JWKS verifier pattern). Enforce RS256, `iss` in `{"https://accounts.google.com", "accounts.google.com"}`, `aud == GOOGLE_CLIENT_ID`, `exp`, `nonce` match via constant-time comparison, non-empty `sub`, non-empty `email`, and strict `email_verified is True`.
  - Catch `httpx.RequestError`, `httpx.HTTPStatusError`, malformed JSON/missing fields, JWT/JWKS verification failures, and SQLAlchemy `IntegrityError` during callback; roll back the DB session on integrity failure, clear OAuth cookies, and redirect to `/login?error=denied`.
- **Retired redirect cleanup:**
  - Remove `ADMIN_URL` from settings and remove `return_to` / `oauth_return` cookie / allowlist helper from the auth router; always redirect to `FRONTEND_URL`.
- **Login page privacy & anti-spoofing:**
  - Redirect unapproved users to `/login?error=not_approved` (no `email` query parameter).
  - Remove `email` query parameter reading and rendering from the login page while preserving existing Aurora Dark styling and layout.
- **Server-side session revocation & logout:**
  - Add `session_version` (non-null integer, server default `1`) to the `users` table via a versioned Alembic migration and ORM model update.
  - Include `ver` (integer `session_version`) and `iat` (UTC timestamp) in issued session JWTs.
  - Validate `payload.get("ver") == user.session_version` inside the shared cookie-user loader used by both business routes and cookie break-glass admin routes; reject missing, non-integer, or mismatched `ver` with HTTP 401.
  - Change the logout endpoint so it does not require `get_current_user`: if a valid session JWT cookie is present and decodes to a user ID whose `ver` matches, atomically increment `users.session_version` in PostgreSQL; in all cases (valid, expired, invalid, or missing cookie), clear the `session` cookie with matched cookie attributes and return HTTP 200 `{"ok": true}`.
- **JWT configuration hardening:**
  - Lower default `JWT_EXPIRE_DAYS` from 30 to 14.
  - Require `JWT_SECRET` (after stripping whitespace) to be at least 32 characters long in settings validation.

## Testing Decisions

- Good tests verify external HTTP, database, and UI behavior at the highest practical seam rather than asserting internal private helper structure.
- **Backend HTTP & DB seam:** Exercise the FastAPI ASGI app (`GET /api/auth/google`, `GET /api/auth/google/callback`, `GET /api/auth/me`, `POST /api/auth/logout`) with mocked Google token + JWKS HTTP responses signed by a test RSA keypair (prior art: existing cockpit JWKS auth tests and auth endpoint tests). Verify PKCE challenge/verifier roundtrip, `nonce` check, `iss`/`aud`/`exp` rejection, `email_verified: false` rejection, network/DB error fallback, `session_version` revocation after logout, idempotent logout on expired/missing cookies, and Alembic schema drift guard.
- **Frontend seam:** Component test for the login page confirming `error=not_approved` displays the static unapproved message and ignores any `email` query parameter.

## Out of Scope

- Replacing the custom FastAPI OAuth flow with an external OAuth library (e.g., Authlib).
- Replacing cookie JWTs with opaque DB session tables or refresh-token rotation.
- Changes to Cockpit Dual-Auth (`require_any_admin` RS256/JWKS verification) or admin user-management endpoints.
- Rate-limiting middleware for public endpoints or changing the boot-time owner promotion mechanism beyond the `email_verified` gate.
- UI redesign or changes to `docs/design.md` tokens.

## Further Notes

- Existing users with previously issued JWTs (lacking a `ver` claim) will be logged out once after deployment and simply sign in again via Google SSO.
- Keep `docs/architektur.md` accurate if any documented auth behavior changes (e.g. OIDC + PKCE + session_version revocation).
