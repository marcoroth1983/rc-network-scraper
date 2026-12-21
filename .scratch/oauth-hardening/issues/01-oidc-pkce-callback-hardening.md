# 01: OIDC ID-Token Verification, PKCE (S256), Callback Hardening & Redirect Cleanup

**What to build:** Upgrade the Google SSO login and callback flow to OpenID Connect with PKCE (`S256`) and `nonce` verification against Google's JWKS (enforcing `email_verified === true` and removing the legacy v2 userinfo call), remove the retired `ADMIN_URL` / `oauth_return` redirect path, handle Google network and database conflicts cleanly without HTTP 500s, and remove the `email` query parameter from the unapproved-user redirect and login screen.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `GET /api/auth/google` generates cryptographic `state`, `nonce`, and PKCE `code_verifier`, redirects to Google with `code_challenge` (`S256`), `code_challenge_method=S256`, and `nonce`, and stores `oauth_state`, `oauth_verifier`, and `oauth_nonce` in `HttpOnly`, `SameSite=Lax`, 300 s cookies with matched attributes.
- [ ] `GET /api/auth/google/callback` validates `oauth_state`, sends `code_verifier` in the token exchange, verifies Google's returned `id_token` via Google's cached async JWKS (`RS256`, `iss`, `aud`, `exp`, constant-time `nonce`, non-empty `sub` and `email`, strict `email_verified === true`), and does not call Google's v2 userinfo endpoint.
- [ ] Callback failures — including missing/mismatched state/verifier/nonce, invalid or unverified-email `id_token`, Google JWKS or token network/HTTP errors, malformed responses, or database email uniqueness conflicts — clear all OAuth cookies and redirect to `/login?error=denied` instead of raising HTTP 500.
- [ ] Retired `ADMIN_URL` setting and `return_to` / `oauth_return` redirect handling are removed; post-login redirects always target `FRONTEND_URL`.
- [ ] Unapproved users are redirected to `/login?error=not_approved` without an `email` query parameter, and the login page renders a static unapproved notice ignoring any `email` query parameter while preserving Aurora Dark design conformance.
- [ ] Backend HTTP-seam tests (using a test RSA keypair and mocked Google token/JWKS responses) and a frontend login page test cover all new behaviors and edge cases.
