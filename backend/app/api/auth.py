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

_GOOGLE_JWKS: dict = {"keys": [], "fetched": 0.0}
_LAST_UNKNOWN_KID_FETCH: float = 0.0  # global throttle — anti kid-spray
_JWKS_LOCK = asyncio.Lock()
_MAX_JWKS_BYTES = 64 * 1024
_JWKS_TTL = 300        # cache lifespan (seconds)
_KID_COOLDOWN = 30     # min seconds between refetches once the cache is fresh


async def _fetch_google_jwks() -> dict:
    """Fetch Google's JWKS. Raises InvalidTokenError on any failure (fail-closed)."""
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(_GOOGLE_JWKS_URL)
            r.raise_for_status()
            if len(r.content) > _MAX_JWKS_BYTES:
                raise InvalidTokenError("JWKS too large")
            return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise InvalidTokenError(f"JWKS fetch failed: {e}") from e


async def _get_google_key(kid: str) -> Any:
    """Resolve a signing key from the cached/fresh JWKS by kid.

    Raises InvalidTokenError on unknown kid or fetch failure — the callback
    maps that to the denied redirect (fail-closed, never a 500).
    """
    global _LAST_UNKNOWN_KID_FETCH
    now = time.time()
    async with _JWKS_LOCK:
        fresh = now - _GOOGLE_JWKS["fetched"] < _JWKS_TTL
        have = any(k.get("kid") == kid for k in _GOOGLE_JWKS["keys"])
        if not have and (
            not fresh or now - _LAST_UNKNOWN_KID_FETCH >= _KID_COOLDOWN
        ):
            _LAST_UNKNOWN_KID_FETCH = time.time()
            jwks = await _fetch_google_jwks()
            _GOOGLE_JWKS.update(keys=jwks.get("keys", []), fetched=time.time())
        jwk = next((k for k in _GOOGLE_JWKS["keys"] if k.get("kid") == kid), None)
    if jwk is None:
        raise InvalidTokenError("unknown kid")
    return jwt.PyJWK(jwk).key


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
        options={"require": ["exp", "iss", "aud", "sub"]},
    )
    if claims.get("iss") not in _GOOGLE_ISSUERS:
        raise InvalidTokenError("bad iss")
    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not secrets.compare_digest(nonce, expected_nonce):
        raise InvalidTokenError("nonce mismatch")
    if not claims.get("sub"):
        raise InvalidTokenError("empty sub")
    if not claims.get("email"):
        raise InvalidTokenError("empty email")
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
        or not secrets.compare_digest(stored_state, state)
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
            id_token = token_resp.json()["id_token"]
        claims = await _verify_google_id_token(id_token, nonce)
    except (httpx.HTTPError, InvalidTokenError, KeyError, ValueError):
        return _denied_response()

    google_id = claims["sub"]
    email = claims["email"]
    name = claims.get("name")

    # Upsert user (update email/name if returning user). A unique-email
    # collision rolls back and fails closed instead of raising a 500.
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
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return _denied_response()
    row = result.fetchone()
    user_id, is_approved, session_version = row[0], row[1], row[2]

    if not is_approved:
        response = RedirectResponse(f"{settings.FRONTEND_URL}/login?error=not_approved")
        _clear_oauth_cookies(response)
        return response

    # PLAN-033: record successful, approved login for usage metrics
    await session.execute(
        text("INSERT INTO login_events (user_id) VALUES (:uid)"),
        {"uid": user_id},
    )
    await session.commit()

    token = create_jwt(user_id, session_version)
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