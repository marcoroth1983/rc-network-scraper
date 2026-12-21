"""Google OIDC login (Authorization Code + PKCE S256) + session management.

The flow verifies Google's ID token against Google's cached JWKS (RS256,
iss/aud/exp/nonce/sub/email, strict email_verified) and no longer calls the
legacy v2 userinfo endpoint. All handshake state lives in HttpOnly,
SameSite=Lax cookies with a 300 s TTL; every callback exit path clears them
and fails closed to /login?error=denied.
"""
import asyncio
import base64
import hashlib
import secrets
import time
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from jwt import InvalidTokenError
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.config import settings
from app.db import get_session
from app.models import User
from app.security import create_jwt, decode_jwt

router = APIRouter()

_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}

_OAUTH_COOKIE_TTL = 300  # seconds — handshake cookies live 5 minutes


# ---------------------------------------------------------------------------
# Cookie helpers
# ---------------------------------------------------------------------------


def _cookie_domain_kwargs() -> dict[str, str]:
    """Return domain kwarg for set_cookie/delete_cookie when COOKIE_DOMAIN is configured."""
    return {"domain": settings.COOKIE_DOMAIN} if settings.COOKIE_DOMAIN else {}


def _cookie_kwargs(*, max_age: int | None = None) -> dict:
    """Return full attribute dict for set_cookie/delete_cookie calls.

    Centralises path, httponly, samesite, secure, and domain so every call site
    is guaranteed to use identical attributes — mismatches silently prevent
    browsers from deleting cookies (HIGH-1).
    """
    kwargs: dict = {
        "path": "/",
        "httponly": True,
        "samesite": "lax",
        "secure": settings.COOKIE_SECURE,
        **_cookie_domain_kwargs(),
    }
    if max_age is not None:
        kwargs["max_age"] = max_age
    return kwargs


_OAUTH_COOKIE_NAMES = ("oauth_state", "oauth_verifier", "oauth_nonce")


def _clear_oauth_cookies(resp: RedirectResponse) -> None:
    """Delete all three handshake cookies with fully-matched attributes."""
    for name in _OAUTH_COOKIE_NAMES:
        resp.delete_cookie(name, **_cookie_kwargs())


def _denied_response() -> RedirectResponse:
    """Fail-closed redirect to the login error state, clearing handshake cookies."""
    resp = RedirectResponse(f"{settings.FRONTEND_URL}/login?error=denied")
    _clear_oauth_cookies(resp)
    return resp


# ---------------------------------------------------------------------------
# PKCE (RFC 7636, S256)
# ---------------------------------------------------------------------------


def _pkce_challenge(verifier: str) -> str:
    """S256: base64url(sha256(verifier)) without padding."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


# ---------------------------------------------------------------------------
# Google JWKS cache + ID token verification (mirrors the cockpit_auth pattern:
# async httpx, size cap, TTL, unknown-kid cooldown, asyncio.Lock, single replica)
# ---------------------------------------------------------------------------

_GOOGLE_JWKS: dict = {"keys": [], "fetched": None}  # fetched: monotonic ts of last SUCCESSFUL fetch
_LAST_FETCH_ATTEMPT: float | None = None  # monotonic ts of last fetch ATTEMPT (success or failure)
_JWKS_LOCK = asyncio.Lock()
_MAX_JWKS_BYTES = 64 * 1024
_JWKS_TTL = 300        # cache lifespan (seconds)
_KID_COOLDOWN = 30     # min seconds between fetch attempts (anti kid-spray / outage throttle)


def _validate_jwks(payload: Any) -> list[dict]:
    """Validate a decoded JWKS payload's shape and return its keys list.

    Raises InvalidTokenError unless payload is a JSON object with a non-empty
    list of key objects, each carrying a non-empty string kid — malformed data
    must never reach the shared cache.
    """
    if not isinstance(payload, dict):
        raise InvalidTokenError("JWKS payload is not a JSON object")
    keys = payload.get("keys")
    if not isinstance(keys, list) or not keys:
        raise InvalidTokenError("JWKS payload has no non-empty keys list")
    for k in keys:
        kid = k.get("kid") if isinstance(k, dict) else None
        if not isinstance(kid, str) or not kid:
            raise InvalidTokenError("JWKS key missing non-empty string kid")
    return keys


async def _fetch_google_jwks() -> list[dict]:
    """Fetch and validate Google's JWKS. Raises InvalidTokenError on any failure
    (fail-closed); the returned keys list is guaranteed well-formed AND every
    entry is guaranteed to yield a usable signing key."""
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(_GOOGLE_JWKS_URL)
            r.raise_for_status()
            if len(r.content) > _MAX_JWKS_BYTES:
                raise InvalidTokenError("JWKS too large")
            keys = _validate_jwks(r.json())
    except (httpx.HTTPError, ValueError) as e:
        raise InvalidTokenError(f"JWKS fetch failed: {e}") from e
    # Construct EVERY signing key before returning: a structurally valid envelope
    # with unusable key material (e.g. RSA missing n/e) must never reach the
    # shared cache or mark it fresh — only _LAST_FETCH_ATTEMPT is updated by the
    # caller, so the cooldown still throttles retries (F1).
    for entry in keys:
        try:
            jwt.PyJWK(entry).key
        except (jwt.PyJWTError, TypeError, ValueError, KeyError) as e:
            # PyJWTError covers InvalidTokenError AND InvalidKeyError (e.g. RSA
            # entry missing n/e) — both normalize to InvalidTokenError here.
            raise InvalidTokenError(f"unusable JWK: {e}") from e
    return keys


async def _get_google_key(kid: str) -> Any:
    """Resolve a signing key from the cached/fresh JWKS by kid.

    Cache age and the fetch cooldown are computed with time.monotonic() under
    the lock. An expired cache is always refreshed (even for a known kid) and
    is never trusted while stale: if the refresh fails or is in cooldown, this
    fails closed. Raises InvalidTokenError on unknown kid or any unusable key.
    """
    global _LAST_FETCH_ATTEMPT
    async with _JWKS_LOCK:
        now = time.monotonic()
        fresh = (
            _GOOGLE_JWKS["fetched"] is not None
            and now - _GOOGLE_JWKS["fetched"] < _JWKS_TTL
        )
        have = any(k.get("kid") == kid for k in _GOOGLE_JWKS["keys"])
        if not fresh or not have:
            cooldown_ok = (
                _LAST_FETCH_ATTEMPT is None
                or now - _LAST_FETCH_ATTEMPT >= _KID_COOLDOWN
            )
            if cooldown_ok:
                _LAST_FETCH_ATTEMPT = now
                try:
                    keys = await _fetch_google_jwks()
                except InvalidTokenError:
                    keys = None  # keep whatever cache we have; fail closed below if stale
                if keys is not None:
                    _GOOGLE_JWKS.update(keys=keys, fetched=time.monotonic())
                    fresh = True
            if not fresh:
                # Cache is cold/expired and a refresh is unavailable (failed or
                # in cooldown) — deny rather than trust stale keys.
                raise InvalidTokenError("JWKS cache stale and refresh unavailable")
        jwk = next((k for k in _GOOGLE_JWKS["keys"] if k.get("kid") == kid), None)
    if jwk is None:
        raise InvalidTokenError("unknown kid")
    try:
        return jwt.PyJWK(jwk).key
    except (jwt.PyJWTError, TypeError, AttributeError, ValueError) as e:
        raise InvalidTokenError(f"unusable JWK: {e}") from e


async def _verify_google_id_token(id_token: str, expected_nonce: str) -> dict:
    """Verify a Google OIDC ID token. Raises InvalidTokenError on any failure.

    Enforces RS256 only (no embedded-key headers), signature via Google's JWKS,
    iss in the two accepted Google issuers, aud == GOOGLE_CLIENT_ID, exp, nonce
    (constant-time), non-empty sub and email, and strict email_verified is True.
    """
    header = jwt.get_unverified_header(id_token)
    if header.get("alg") != "RS256" or "kid" not in header:
        raise InvalidTokenError("bad alg/kid")
    if any(k in header for k in ("jku", "x5u", "jwk", "x5c")):
        raise InvalidTokenError("embedded key header rejected")
    key = await _get_google_key(header["kid"])
    claims = jwt.decode(
        id_token,
        key,
        algorithms=["RS256"],
        audience=settings.GOOGLE_CLIENT_ID,
        # strict_aud: the aud claim must be a single value exactly equal to
        # GOOGLE_CLIENT_ID — an audience ARRAY containing the client ID is rejected.
        options={"require": ["exp", "iss", "aud", "sub"], "strict_aud": True},
    )
    if claims.get("iss") not in _GOOGLE_ISSUERS:
        raise InvalidTokenError("bad iss")
    nonce = claims.get("nonce")
    # Compare UTF-8 bytes: str compare_digest rejects non-ASCII with TypeError.
    if (
        not isinstance(nonce, str)
        or not secrets.compare_digest(nonce.encode("utf-8"), expected_nonce.encode("utf-8"))
    ):
        raise InvalidTokenError("nonce mismatch")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidTokenError("missing or empty sub")
    email = claims.get("email")
    if not isinstance(email, str) or not email:
        raise InvalidTokenError("missing or empty email")
    name = claims.get("name")
    if name is not None and not isinstance(name, str):
        raise InvalidTokenError("name must be a string or absent")
    if claims.get("email_verified") is not True:
        raise InvalidTokenError("email not verified")
    return claims


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.get("/auth/google")
async def auth_google() -> RedirectResponse:
    """Redirect browser to Google's OIDC consent screen (Authorization Code + PKCE)."""
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(32)
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": f"{settings.PUBLIC_BASE_URL}/api/auth/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "code_challenge": _pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
        "nonce": nonce,
    }
    response = RedirectResponse(f"{_GOOGLE_AUTH_URL}?{urlencode(params)}")
    for name, value in (
        ("oauth_state", state),
        ("oauth_verifier", code_verifier),
        ("oauth_nonce", nonce),
    ):
        response.set_cookie(name, value, **_cookie_kwargs(max_age=_OAUTH_COOKIE_TTL))
    return response


@router.get("/auth/google/callback")
async def auth_google_callback(
    request: Request,
    session: AsyncSession = Depends(get_session),
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """Handle the Google OIDC callback. Fails closed to /login?error=denied."""
    # User denied consent, or a malformed callback
    if error or not code or not state:
        return _denied_response()

    # CSRF state + handshake cookies
    stored_state = request.cookies.get("oauth_state")
    code_verifier = request.cookies.get("oauth_verifier")
    nonce = request.cookies.get("oauth_nonce")
    if (
        not stored_state
        or not code_verifier
        or not nonce
        # UTF-8 bytes: non-ASCII query values must deny, not raise TypeError.
        or not secrets.compare_digest(stored_state.encode("utf-8"), state.encode("utf-8"))
    ):
        return _denied_response()

    # Token exchange (with PKCE verifier) + ID token verification.
    # Every Google/JWT failure fails closed — never an HTTP 500.
    redirect_uri = f"{settings.PUBLIC_BASE_URL}/api/auth/google/callback"
    try:
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                _GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                    "code_verifier": code_verifier,
                },
            )
            token_resp.raise_for_status()
            payload = token_resp.json()
            if not isinstance(payload, dict):
                raise InvalidTokenError("malformed token response")
            id_token = payload.get("id_token")
            if not isinstance(id_token, str) or not id_token:
                raise InvalidTokenError("missing or empty id_token")
        claims = await _verify_google_id_token(id_token, nonce)
    except (httpx.HTTPError, InvalidTokenError, KeyError, ValueError):
        return _denied_response()

    # Claim types are validated in _verify_google_id_token — safe to use here.
    google_id = claims["sub"]
    email = claims["email"]
    name = claims.get("name")

    # Single transaction: upsert (RETURNING id, is_approved, session_version
    # under the row lock), approval decision, login event, and JWT signing all
    # complete before ONE commit. Any IntegrityError (unique-email collision
    # or FK violation from a concurrent hard-delete) rolls back and fails
    # closed instead of raising a 500.
    try:
        result = await session.execute(
            text("""
                INSERT INTO users (google_id, email, name)
                VALUES (:google_id, :email, :name)
                ON CONFLICT (google_id) DO UPDATE
                  SET email = EXCLUDED.email, name = EXCLUDED.name
                RETURNING id, is_approved, session_version
            """),
            {"google_id": google_id, "email": email, "name": name},
        )
        row = result.fetchone()
        user_id, is_approved, session_version = row[0], row[1], row[2]

        if not is_approved:
            # Commit the upsert only — no login event, no JWT.
            await session.commit()
            response = RedirectResponse(f"{settings.FRONTEND_URL}/login?error=not_approved")
            _clear_oauth_cookies(response)
            return response

        # PLAN-033: record successful, approved login for usage metrics
        await session.execute(
            text("INSERT INTO login_events (user_id) VALUES (:uid)"),
            {"uid": user_id},
        )
        token = create_jwt(user_id, session_version)
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return _denied_response()
    response = RedirectResponse(settings.FRONTEND_URL)
    _clear_oauth_cookies(response)
    response.set_cookie("session", token, **_cookie_kwargs(max_age=settings.JWT_EXPIRE_DAYS * 86400))
    return response


@router.get("/auth/me")
async def auth_me(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Return current authenticated user. 401 if not authenticated."""
    await session.execute(
        text("UPDATE users SET last_seen_at = now() WHERE id = :uid"),
        {"uid": user.id},
    )
    await session.commit()
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
    }


@router.post("/auth/logout")
async def auth_logout(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> JSONResponse:
    """Idempotent logout: always clears the session cookie with matched
    attributes and returns 200 {"ok": true} — even for missing, expired,
    invalid, or unapproved cookies (no get_current_user dependency).

    When a valid, non-expired session JWT with integer `sub` and integer `ver`
    is present, it atomically increments users.session_version ONLY while the
    stored version still matches the token's `ver` — so a stolen/copied token
    from this session is revoked immediately, while a stale token from an
    older login can never bump a newer session's version.
    """
    token = request.cookies.get("session")
    if token:
        try:
            payload = decode_jwt(token)
            user_id = int(payload["sub"])
            ver = payload.get("ver")
        except (jwt.PyJWTError, KeyError, ValueError):
            pass  # expired/invalid token — still clear the cookie below
        else:
            # bool is an int subclass in Python — reject booleans explicitly.
            if isinstance(ver, int) and not isinstance(ver, bool):
                await session.execute(
                    text(
                        "UPDATE users SET session_version = session_version + 1 "
                        "WHERE id = :uid AND session_version = :ver"
                    ),
                    {"uid": user_id, "ver": ver},
                )
                await session.commit()

    response = JSONResponse({"ok": True})
    response.delete_cookie("session", **_cookie_kwargs())
    return response