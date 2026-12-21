"""Tests for the OIDC/PKCE Google login flow, callback hardening, and cookie helpers.

HTTP-seam tests exercise GET /api/auth/google and GET /api/auth/google/callback
against the ASGI app with mocked Google token + JWKS responses signed by a test
RSA keypair. No live external requests are made.
"""

from __future__ import annotations

import base64
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import app.api.auth as auth_mod
from app.config import Settings, settings

# Sentinel for _make_handler to distinguish "not provided" from None
_UNSET = object()

# ---------------------------------------------------------------------------
# Test RSA keypair — generated once per module
# ---------------------------------------------------------------------------

_TEST_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_TEST_PUBLIC_KEY = _TEST_PRIVATE_KEY.public_key()
_TEST_KID = "test-google-kid-1"

_GOOGLE_SUB = "google-sub-123"
_GOOGLE_EMAIL = "user@example.com"


def _b64url_uint(value: int) -> str:
    size = (value.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(value.to_bytes(size, "big")).rstrip(b"=").decode()


def _google_jwks(kid: str = _TEST_KID) -> dict:
    nums = _TEST_PUBLIC_KEY.public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": kid,
                "use": "sig",
                "alg": "RS256",
                "n": _b64url_uint(nums.n),
                "e": _b64url_uint(nums.e),
            }
        ]
    }


def _mint_id_token(
    *,
    sub: str = _GOOGLE_SUB,
    email: str = _GOOGLE_EMAIL,
    email_verified: bool | str = True,
    nonce: str = "test-nonce",
    iss: str = "https://accounts.google.com",
    aud: str | list[str] | None = None,
    exp_offset: int = 300,
    kid: str | None = _TEST_KID,
) -> str:
    """Mint a Google-style RS256 ID token with the test keypair."""
    now = int(time.time())
    payload = {
        "iss": iss,
        "aud": aud if aud is not None else settings.GOOGLE_CLIENT_ID,
        "sub": sub,
        "exp": now + exp_offset,
        "iat": now,
        "nonce": nonce,
        "email": email,
        "email_verified": email_verified,
        "name": "Test User",
    }
    headers = {"kid": kid} if kid is not None else {}
    return jwt.encode(payload, _TEST_PRIVATE_KEY, algorithm="RS256", headers=headers)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_google_jwks_cache():
    """Isolate the module-level Google JWKS cache between tests."""
    auth_mod._GOOGLE_JWKS.update(keys=[], fetched=None)
    auth_mod._LAST_FETCH_ATTEMPT = None
    yield
    auth_mod._GOOGLE_JWKS.update(keys=[], fetched=None)
    auth_mod._LAST_FETCH_ATTEMPT = None


class _FakeClock:
    """Controllable stand-in for the module's time source (monotonic only)."""

    def __init__(self, start: float = 1000.0):
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _TrackingSession:
    """AsyncSession proxy that counts commits/rollbacks and can inject an
    IntegrityError on a chosen statement — verifies the single-transaction
    login behavior and the fail-closed DB-conflict path."""

    def __init__(self, inner, *, fail_on: str | None = None):
        self._inner = inner
        self._fail_on = fail_on
        self.commits = 0
        self.rollbacks = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def execute(self, statement, *args, **kwargs):
        if self._fail_on and self._fail_on in str(statement):
            raise IntegrityError(str(statement), {}, RuntimeError("FK violation"))
        return await self._inner.execute(statement, *args, **kwargs)

    async def commit(self):
        self.commits += 1
        await self._inner.commit()

    async def rollback(self):
        self.rollbacks += 1
        await self._inner.rollback()


# Captured at import time, before any test-time patching — lets
# _install_google_mock be called repeatedly within one test while still
# wrapping the REAL client each time.
_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _install_google_mock(monkeypatch, handler) -> list:
    """Patch httpx.AsyncClient so every client uses MockTransport(handler).

    Returns the list that accumulates (url, body) tuples for assertions.
    """
    requests: list[tuple[str, bytes]] = []

    def _wrapped_handler(request: httpx.Request) -> httpx.Response:
        requests.append((str(request.url), request.content))
        return handler(request)

    def factory(**kwargs):
        kwargs["transport"] = httpx.MockTransport(_wrapped_handler)
        return _REAL_ASYNC_CLIENT(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return requests


def _make_handler(
    *,
    id_token: str | None = None,
    token_status: int = 200,
    token_exc: Exception | None = None,
    token_body: object = _UNSET,
    jwks_exc: Exception | None = None,
    jwks: dict | None = None,
    jwks_body: object = _UNSET,
) :
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == auth_mod._GOOGLE_TOKEN_URL:
            if token_exc is not None:
                raise token_exc
            if token_body is not _UNSET:
                if token_body is None:
                    # httpx treats json=None as an EMPTY body, not JSON null.
                    return httpx.Response(
                        token_status,
                        content=b"null",
                        headers={"content-type": "application/json"},
                    )
                return httpx.Response(token_status, json=token_body)
            body = {"id_token": id_token} if id_token is not None else {}
            return httpx.Response(token_status, json=body)
        if url == auth_mod._GOOGLE_JWKS_URL:
            if jwks_exc is not None:
                raise jwks_exc
            if jwks_body is not _UNSET:
                if jwks_body is None:
                    # httpx treats json=None as an EMPTY body, not JSON null.
                    return httpx.Response(
                        200,
                        content=b"null",
                        headers={"content-type": "application/json"},
                    )
                return httpx.Response(200, json=jwks_body)
            return httpx.Response(200, json=jwks if jwks is not None else _google_jwks())
        return httpx.Response(404)

    return handler


def _connect_error(request: httpx.Request) -> httpx.ConnectError:
    return httpx.ConnectError("network down", request=request)


async def _handshake(client: AsyncClient) -> dict:
    """Run GET /api/auth/google and return parsed handshake data."""
    resp = await client.get("/api/auth/google")
    assert resp.status_code in (302, 307)
    loc = urlparse(resp.headers["location"])
    query = parse_qs(loc.query)
    return {
        "response": resp,
        "location": loc,
        "query": query,
        "state": query["state"][0],
        "nonce": query["nonce"][0],
        "code_challenge": query["code_challenge"][0],
        "cookies": dict(resp.cookies),
    }


async def _seed_callback_cookies(client: AsyncClient, handshake: dict) -> None:
    """Copy the three handshake cookies into the client jar for the callback call."""
    for name in ("oauth_state", "oauth_verifier", "oauth_nonce"):
        client.cookies.set(name, handshake["cookies"][name], domain="test", path="/")


def _set_cookie_headers(resp: httpx.Response) -> list[str]:
    return resp.headers.get_list("set-cookie")


def _assert_oauth_cookies_cleared(resp: httpx.Response) -> None:
    headers = _set_cookie_headers(resp)
    for name in ("oauth_state", "oauth_verifier", "oauth_nonce"):
        matching = [h for h in headers if h.startswith(f"{name}=")]
        assert matching, f"{name} deletion cookie missing"
        assert "Max-Age=0" in matching[0], f"{name} not expired"


# ---------------------------------------------------------------------------
# Session revocation helpers (server-side session_version)
# ---------------------------------------------------------------------------


@pytest.fixture()
async def cookie_client(test_engine):
    """AsyncClient with the REAL cookie auth dependencies (only get_session
    overridden to hit the test DB). Used to exercise session_version checks
    end-to-end through GET /api/auth/me and the break-glass admin path."""
    from app.db import get_session
    from app.main import app
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )

    async def _override_get_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_get_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def _seed_user(
    db_session,
    *,
    google_id: str,
    email: str,
    approved: bool = True,
    role: str = "member",
    session_version: int = 1,
) -> int:
    """Insert a user with an explicit session_version; return its id."""
    row = await db_session.execute(
        text(
            "INSERT INTO users (google_id, email, name, is_approved, role, session_version) "
            "VALUES (:g, :e, 'Session User', :a, :r, :sv) RETURNING id"
        ),
        {"g": google_id, "e": email, "a": approved, "r": role, "sv": session_version},
    )
    await db_session.commit()
    return row.scalar_one()


async def _session_version(db_session, user_id: int) -> int:
    row = await db_session.execute(
        text("SELECT session_version FROM users WHERE id = :uid"), {"uid": user_id}
    )
    return row.scalar_one()


def _mint_session_jwt(
    user_id: int,
    *,
    ver=None,
    include_ver: bool = True,
    expired: bool = False,
) -> str:
    """Mint a session JWT signed with the app's HS256 secret."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now - timedelta(seconds=60),
        "exp": now + (timedelta(seconds=-60) if expired else timedelta(days=1)),
    }
    if include_ver:
        payload["ver"] = ver
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


# ---------------------------------------------------------------------------
# PKCE helper — pure unit tests
# ---------------------------------------------------------------------------


class TestPkceChallenge:
    def test_rfc7636_appendix_b_vector(self):
        """RFC 7636 Appendix B: known verifier → known S256 challenge."""
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        assert auth_mod._pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    def test_challenge_differs_from_plain_verifier(self):
        verifier = "a" * 43
        challenge = auth_mod._pkce_challenge(verifier)
        assert challenge != verifier
        assert "=" not in challenge  # base64url without padding


# ---------------------------------------------------------------------------
# Settings cleanup
# ---------------------------------------------------------------------------


def test_admin_url_setting_removed():
    """The retired ADMIN_URL setting must no longer exist."""
    assert not hasattr(settings, "ADMIN_URL")


# ---------------------------------------------------------------------------
# _cookie_domain_kwargs — pure unit tests
# ---------------------------------------------------------------------------


class TestCookieDomainKwargs:
    """Unit tests for _cookie_domain_kwargs helper."""

    def test_returns_empty_dict_when_cookie_domain_not_set(self, monkeypatch):
        monkeypatch.setattr(settings, "COOKIE_DOMAIN", "", raising=False)
        assert auth_mod._cookie_domain_kwargs() == {}

    def test_returns_domain_kwarg_when_cookie_domain_set(self, monkeypatch):
        monkeypatch.setattr(settings, "COOKIE_DOMAIN", ".rcn-scout.d2x-labs.de", raising=False)
        assert auth_mod._cookie_domain_kwargs() == {"domain": ".rcn-scout.d2x-labs.de"}


# ---------------------------------------------------------------------------
# GET /api/auth/google — login initiation
# ---------------------------------------------------------------------------


class TestAuthGoogleEndpoint:
    @pytest.mark.asyncio
    async def test_sets_pkce_oidc_params_and_handshake_cookies(self, api_client, monkeypatch):
        """Login initiation sends code_challenge (S256), nonce, state and stores
        oauth_state / oauth_verifier / oauth_nonce in HttpOnly SameSite=Lax
        300 s cookies."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")

        hs = await _handshake(api_client)

        assert hs["location"].netloc == "accounts.google.com"
        assert hs["location"].path == "/o/oauth2/v2/auth"
        assert hs["query"]["response_type"] == ["code"]
        assert hs["query"]["code_challenge_method"] == ["S256"]
        assert hs["query"]["code_challenge"] == [hs["code_challenge"]]
        assert "openid" in hs["query"]["scope"][0]

        # PKCE roundtrip: challenge must equal S256(verifier) from the cookie
        import hashlib

        verifier = hs["cookies"]["oauth_verifier"]
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        assert hs["code_challenge"] == expected

        headers = _set_cookie_headers(hs["response"])
        assert len(headers) == 3
        for h in headers:
            assert "HttpOnly" in h
            assert "SameSite=lax" in h
            assert "Max-Age=300" in h
            assert "Path=/" in h

    @pytest.mark.asyncio
    async def test_no_oauth_return_cookie_and_return_to_ignored(self, api_client, monkeypatch):
        """The retired oauth_return redirect mechanism is gone; a return_to query
        parameter must not create any redirect target or cookie."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")

        resp = await api_client.get(
            "/api/auth/google", params={"return_to": "http://evil.example.com"}
        )
        assert resp.status_code in (302, 307)
        assert "oauth_return" not in resp.cookies
        assert "evil.example.com" not in resp.headers["location"]
        names = {h.split("=")[0] for h in _set_cookie_headers(resp)}
        assert names == {"oauth_state", "oauth_verifier", "oauth_nonce"}


# ---------------------------------------------------------------------------
# GET /api/auth/google/callback — hardening
# ---------------------------------------------------------------------------


class TestAuthGoogleCallback:
    @pytest.mark.asyncio
    async def test_happy_path_sets_session_and_skips_userinfo(
        self, api_client, db_session, monkeypatch
    ):
        """Valid signed ID token with matching nonce → session cookie, redirect to
        FRONTEND_URL, user upserted, login event recorded, no v2 userinfo call."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        # Existing approved user with a stale email — upsert must refresh it.
        await db_session.execute(
            text(
                "INSERT INTO users (google_id, email, name, is_approved) "
                "VALUES (:g, 'old@example.com', 'Old Name', TRUE)"
            ),
            {"g": _GOOGLE_SUB},
        )
        await db_session.commit()

        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"], email=_GOOGLE_EMAIL)
        requests = _install_google_mock(
            monkeypatch, _make_handler(id_token=token)
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )

        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200"
        assert "session" in resp.cookies
        session_cookies = [
            h for h in _set_cookie_headers(resp) if h.startswith("session=")
        ]
        assert session_cookies and "Max-Age=" in session_cookies[0]
        assert "HttpOnly" in session_cookies[0]
        assert "SameSite=lax" in session_cookies[0]

        # PKCE verifier was sent in the token exchange
        token_requests = [
            (u, b) for u, b in requests if u == auth_mod._GOOGLE_TOKEN_URL
        ]
        assert len(token_requests) == 1
        form = parse_qs(token_requests[0][1].decode())
        assert form["code_verifier"] == [hs["cookies"]["oauth_verifier"]]

        # The legacy v2 userinfo endpoint must never be called
        assert not any("oauth2/v2/userinfo" in u for u, _ in requests)

        # User upserted with fresh email, approved, login event recorded
        row = (
            await db_session.execute(
                text("SELECT email, name, is_approved FROM users WHERE google_id = :g"),
                {"g": _GOOGLE_SUB},
            )
        ).one()
        assert row[0] == _GOOGLE_EMAIL
        assert row[2] is True
        events = (
            await db_session.execute(
                text(
                    "SELECT count(*) FROM login_events le "
                    "JOIN users u ON u.id = le.user_id WHERE u.google_id = :g"
                ),
                {"g": _GOOGLE_SUB},
            )
        ).scalar_one()
        assert events == 1

        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_unapproved_user_redirect_without_email(
        self, api_client, db_session, monkeypatch
    ):
        """Unapproved users are redirected to /login?error=not_approved WITHOUT the
        email in the query string, and receive no session cookie."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"], email="secret@example.com")
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=not_approved"
        assert "secret@example.com" not in resp.headers["location"]
        assert "session" not in resp.cookies
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_email_verified_false_denied_and_no_account(
        self, api_client, db_session, monkeypatch
    ):
        """A validly signed ID token with email_verified: false creates no session
        and fails closed to /login?error=denied."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"], email_verified=False)
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        users = (
            await db_session.execute(
                text("SELECT count(*) FROM users WHERE google_id = :g"),
                {"g": _GOOGLE_SUB},
            )
        ).scalar_one()
        assert users == 0
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("missing_cookie", ["oauth_state", "oauth_verifier", "oauth_nonce"])
    async def test_missing_handshake_cookie_denied(
        self, api_client, db_session, monkeypatch, missing_cookie
    ):
        """Any missing handshake cookie fails closed — no token exchange happens.
        The jar keeps the cookies set by GET /api/auth/google; only the omitted
        cookie is deleted via its actual jar domain/path, and the outgoing
        callback request verifiably carries the other two and omits the deleted
        one (each case exercises its own missing-cookie branch)."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)

        # Capture the Cookie header of every outgoing request from this client.
        outgoing_cookie_headers: list[str] = []

        async def _capture(request: httpx.Request) -> None:
            outgoing_cookie_headers.append(request.headers.get("cookie", ""))

        api_client.event_hooks["request"].append(_capture)

        # Delete ONLY the omitted cookie, using its actual jar domain/path.
        removed = False
        for ck in list(api_client.cookies.jar):
            if ck.name == missing_cookie:
                api_client.cookies.jar.clear(domain=ck.domain, path=ck.path, name=ck.name)
                removed = True
        assert removed, f"{missing_cookie} was never in the jar"

        token = _mint_id_token(nonce=hs["nonce"])
        requests = _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        assert not any(u == auth_mod._GOOGLE_TOKEN_URL for u, _ in requests)
        _assert_oauth_cookies_cleared(resp)

        # The outgoing callback request carried the two retained cookies and
        # verifiably omitted the deleted one.
        callback_header = outgoing_cookie_headers[-1]
        assert f"{missing_cookie}=" not in callback_header
        for name in ("oauth_state", "oauth_verifier", "oauth_nonce"):
            if name != missing_cookie:
                assert f"{name}=" in callback_header

    @pytest.mark.asyncio
    async def test_state_mismatch_denied(self, api_client, monkeypatch):
        """A state value that does not match the cookie fails closed — before any
        token exchange with Google happens."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        requests = _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": "attacker-state"},
        )
        assert not any(u == auth_mod._GOOGLE_TOKEN_URL for u, _ in requests)
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_nonce_mismatch_denied(self, api_client, monkeypatch):
        """An ID token whose nonce does not match the handshake nonce is rejected."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce="some-other-nonce")
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "kwargs",
        [
            {"iss": "https://evil.example.com"},          # wrong issuer
            {"aud": "some-other-client-id"},             # wrong audience
            {"aud": [settings.GOOGLE_CLIENT_ID, "other-client-id"]},  # aud ARRAY containing our client ID
            {"exp_offset": -120},                        # expired
        ],
        ids=["wrong-iss", "wrong-aud", "aud-array", "expired"],
    )
    async def test_invalid_claims_denied(self, api_client, monkeypatch, kwargs):
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"], **kwargs)
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

    @pytest.mark.asyncio
    async def test_unknown_kid_denied(self, api_client, monkeypatch):
        """A token signed by a kid absent from Google's JWKS is rejected."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"], kid="attacker-kid")
        _install_google_mock(
            monkeypatch, _make_handler(id_token=token, jwks=_google_jwks(kid="google-kid"))
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

    @pytest.mark.asyncio
    async def test_token_endpoint_http_error_denied_not_500(self, api_client, monkeypatch):
        """Google rejecting the code exchange (e.g. duplicate callback) redirects
        to the denied state instead of raising HTTP 500."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        _install_google_mock(monkeypatch, _make_handler(token_status=400))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_google_network_error_denied_not_500(self, api_client, monkeypatch):
        """A network failure during token exchange fails closed."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        _install_google_mock(
            monkeypatch,
            _make_handler(token_exc=httpx.ConnectError("down")),
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_jwks_unreachable_denied_not_500(self, api_client, monkeypatch):
        """A JWKS fetch failure fails closed instead of raising HTTP 500."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(
            monkeypatch,
            _make_handler(id_token=token, jwks_exc=httpx.ConnectError("down")),
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

    @pytest.mark.asyncio
    async def test_malformed_token_response_denied(self, api_client, monkeypatch):
        """A token response without an id_token field fails closed."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        _install_google_mock(monkeypatch, _make_handler())  # no id_token in response

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

    @pytest.mark.asyncio
    async def test_db_email_conflict_denied_not_500(self, api_client, db_session, monkeypatch):
        """A unique-email collision during the user upsert rolls back and redirects
        to the denied state instead of raising HTTP 500."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        # Another account already owns this email address.
        await db_session.execute(
            text(
                "INSERT INTO users (google_id, email, name, is_approved) "
                "VALUES ('other-google', 'taken@example.com', 'Other', TRUE)"
            )
        )
        await db_session.commit()

        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(
            sub="new-google", email="taken@example.com", nonce=hs["nonce"]
        )
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_user_denied_consent_redirects_to_denied(self, api_client, monkeypatch):
        """Google's error=access_denied callback clears cookies and redirects."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        resp = await api_client.get(
            "/api/auth/google/callback", params={"error": "access_denied"}
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_missing_code_denied(self, api_client, monkeypatch):
        """A callback without a code fails closed."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        resp = await api_client.get(
            "/api/auth/google/callback", params={"state": hs["state"]}
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_non_ascii_state_denied(self, api_client, monkeypatch):
        """A non-ASCII state query value denies cleanly via the cookie-clearing
        redirect instead of raising TypeError from compare_digest."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        requests = _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": "nöün-stàte-ü"},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        assert not any(u == auth_mod._GOOGLE_TOKEN_URL for u, _ in requests)
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "token_body",
        [None, [1, 2, 3], "plain-string", 42],
        ids=["null", "list", "string", "int"],
    )
    async def test_malformed_token_response_shape_denied(
        self, api_client, db_session, monkeypatch, token_body
    ):
        """A token endpoint response that is valid JSON but not an object with a
        non-empty string id_token fails closed instead of raising."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        _install_google_mock(monkeypatch, _make_handler(token_body=token_body))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "jwks_body",
        [
            None,                        # JSON null
            [1, 2, 3],                   # JSON array
            {"keys": []},                # empty keys list
            {"keys": "nope"},            # keys not a list
            {"keys": ["not-a-dict"]},    # non-object key entry
            {"keys": [{"kty": "RSA"}]},  # key without kid
            {"keys": [{"kid": ""}]},     # empty kid
            {"keys": [{"kid": 123}]},    # non-string kid
        ],
        ids=[
            "null", "array", "empty-keys", "keys-str",
            "key-not-dict", "no-kid", "empty-kid", "int-kid",
        ],
    )
    async def test_malformed_jwks_denied_and_cache_not_poisoned(
        self, api_client, db_session, monkeypatch, jwks_body
    ):
        """A malformed JWKS response fails closed (denied redirect, all three
        cookies cleared, no session, no user) and never replaces the cache."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(
            monkeypatch, _make_handler(id_token=token, jwks_body=jwks_body)
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        users = (
            await db_session.execute(
                text("SELECT count(*) FROM users WHERE google_id = :g"),
                {"g": _GOOGLE_SUB},
            )
        ).scalar_one()
        assert users == 0
        _assert_oauth_cookies_cleared(resp)
        # The malformed payload never poisoned the shared cache.
        assert auth_mod._GOOGLE_JWKS["keys"] == []
        assert auth_mod._GOOGLE_JWKS["fetched"] is None

    @pytest.mark.asyncio
    async def test_malformed_jwks_then_valid_jwks_recovers(
        self, api_client, db_session, monkeypatch
    ):
        """After a malformed JWKS response denies a login, the next login with a
        valid JWKS succeeds — the malformed response left no poisoned cache."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        clock = _FakeClock()
        monkeypatch.setattr(auth_mod, "time", clock)
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)

        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)
        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(
            monkeypatch, _make_handler(id_token=token, jwks_body=["poison"])
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies

        # Past the fetch cooldown, Google now serves a valid JWKS.
        clock.advance(auth_mod._KID_COOLDOWN + 1)
        hs2 = await _handshake(api_client)
        token2 = _mint_id_token(nonce=hs2["nonce"])
        _install_google_mock(monkeypatch, _make_handler(id_token=token2))

        resp2 = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs2["state"]},
        )
        assert resp2.status_code in (302, 307)
        assert resp2.headers["location"] == "http://localhost:4200"
        assert "session" in resp2.cookies

    @pytest.mark.asyncio
    async def test_unusable_key_jwks_denies_cache_not_fresh_and_recovers(
        self, api_client, db_session, monkeypatch
    ):
        """A structurally valid JWKS whose matching key is unusable (RSA without
        n/e) fails closed WITHOUT marking the cache fresh or publishing the keys;
        only the fetch attempt is recorded. After the cooldown a valid JWKS
        restores login cleanly."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        clock = _FakeClock()
        monkeypatch.setattr(auth_mod, "time", clock)
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)

        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)
        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(
            monkeypatch,
            _make_handler(
                id_token=token,
                jwks_body={"keys": [{"kid": _TEST_KID, "kty": "RSA"}]},
            ),
        )

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        _assert_oauth_cookies_cleared(resp)
        # The unusable key never reached the cache and the cache is NOT fresh.
        assert auth_mod._GOOGLE_JWKS["keys"] == []
        assert auth_mod._GOOGLE_JWKS["fetched"] is None
        # The failed fetch attempt IS recorded so the cooldown throttles retries.
        assert auth_mod._LAST_FETCH_ATTEMPT is not None

        # Past the fetch cooldown, Google serves a valid JWKS — login recovers.
        clock.advance(auth_mod._KID_COOLDOWN + 1)
        hs2 = await _handshake(api_client)
        token2 = _mint_id_token(nonce=hs2["nonce"])
        _install_google_mock(monkeypatch, _make_handler(id_token=token2))

        resp2 = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs2["state"]},
        )
        assert resp2.status_code in (302, 307)
        assert resp2.headers["location"] == "http://localhost:4200"
        assert "session" in resp2.cookies

    @pytest.mark.asyncio
    async def test_expired_cache_known_kid_refreshes_and_fails_closed_on_failure(
        self, api_client, db_session, monkeypatch
    ):
        """A known kid in an EXPIRED cache still triggers a JWKS refresh; if the
        refresh fails, the callback fails closed instead of trusting stale keys."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        clock = _FakeClock()
        monkeypatch.setattr(auth_mod, "time", clock)
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)
        token = _mint_id_token(nonce=hs["nonce"])
        requests = _install_google_mock(monkeypatch, _make_handler(id_token=token))

        # Prime the cache with a successful login.
        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert "session" in resp.cookies
        assert sum(1 for u, _ in requests if u == auth_mod._GOOGLE_JWKS_URL) == 1

        # Expire the cache; Google's JWKS endpoint now fails.
        clock.advance(auth_mod._JWKS_TTL + 1)
        hs2 = await _handshake(api_client)
        token2 = _mint_id_token(nonce=hs2["nonce"])
        requests2 = _install_google_mock(
            monkeypatch,
            _make_handler(id_token=token2, jwks_exc=httpx.ConnectError("down")),
        )

        resp2 = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs2["state"]},
        )
        assert resp2.status_code in (302, 307)
        assert resp2.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp2.cookies
        # A refresh WAS attempted even though the kid was already cached.
        assert any(u == auth_mod._GOOGLE_JWKS_URL for u, _ in requests2)

    @pytest.mark.asyncio
    async def test_cold_cache_fetch_failure_respects_cooldown(
        self, api_client, db_session, monkeypatch
    ):
        """Multiple callbacks during a cold-cache JWKS outage trigger only ONE
        fetch attempt; the rest fail closed within the cooldown window instead
        of hammering Google."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        clock = _FakeClock()
        monkeypatch.setattr(auth_mod, "time", clock)
        # The JWKS fetch happens before the nonce check, so a single fixed
        # token drives all three callbacks.
        token = _mint_id_token(nonce="fixed-nonce")
        requests = _install_google_mock(
            monkeypatch,
            _make_handler(id_token=token, jwks_exc=httpx.ConnectError("down")),
        )

        for _ in range(3):
            hs = await _handshake(api_client)
            resp = await api_client.get(
                "/api/auth/google/callback",
                params={"code": "auth-code", "state": hs["state"]},
            )
            assert resp.status_code in (302, 307)
            assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
            assert "session" not in resp.cookies

        # Cooldown throttles the 2nd and 3rd callbacks — exactly one fetch.
        assert sum(1 for u, _ in requests if u == auth_mod._GOOGLE_JWKS_URL) == 1


# ---------------------------------------------------------------------------
# Single-transaction login callback (upsert + approval + event + JWT in ONE txn)
# ---------------------------------------------------------------------------


class TestSingleTransactionLogin:
    async def _run_callback_with_tracking_session(
        self, api_client, test_engine, monkeypatch, *, fail_on: str | None
    ):
        """Run a full callback against a session proxy that counts commits and
        can inject an IntegrityError on a chosen statement."""
        from app.db import get_session
        from app.main import app

        factory = async_sessionmaker(
            bind=test_engine, class_=AsyncSession, expire_on_commit=False
        )
        tracked: list[_TrackingSession] = []

        async def _override_get_session():
            async with factory() as session:
                t = _TrackingSession(session, fail_on=fail_on)
                tracked.append(t)
                yield t

        app.dependency_overrides[get_session] = _override_get_session
        try:
            hs = await _handshake(api_client)
            await _seed_callback_cookies(api_client, hs)
            token = _mint_id_token(nonce=hs["nonce"])
            _install_google_mock(monkeypatch, _make_handler(id_token=token))
            resp = await api_client.get(
                "/api/auth/google/callback",
                params={"code": "auth-code", "state": hs["state"]},
            )
        finally:
            app.dependency_overrides.pop(get_session, None)
        return resp, tracked[0]

    @pytest.mark.asyncio
    async def test_approved_login_commits_exactly_once(
        self, api_client, db_session, test_engine, monkeypatch
    ):
        """The approved path completes upsert + login event + JWT signing before
        a SINGLE commit — no intermediate commit releases the row lock."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)

        resp, tracker = await self._run_callback_with_tracking_session(
            api_client, test_engine, monkeypatch, fail_on=None
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200"
        assert "session" in resp.cookies
        assert tracker.commits == 1
        assert tracker.rollbacks == 0
        events = (
            await db_session.execute(text("SELECT count(*) FROM login_events"))
        ).scalar_one()
        assert events == 1
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_unapproved_login_commits_upsert_only(
        self, api_client, db_session, test_engine, monkeypatch
    ):
        """The unapproved branch commits the upsert without inserting a login
        event or signing a JWT — one commit, not_approved redirect."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        await _seed_user(
            db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL, approved=False
        )

        resp, tracker = await self._run_callback_with_tracking_session(
            api_client, test_engine, monkeypatch, fail_on=None
        )
        assert resp.status_code in (302, 307)
        assert resp.headers["location"] == "http://localhost:4200/login?error=not_approved"
        assert "session" not in resp.cookies
        assert tracker.commits == 1
        assert tracker.rollbacks == 0
        events = (
            await db_session.execute(text("SELECT count(*) FROM login_events"))
        ).scalar_one()
        assert events == 0
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_login_events_integrity_error_fails_closed(
        self, api_client, db_session, test_engine, monkeypatch
    ):
        """An IntegrityError on the login_events insert (e.g. FK violation from a
        concurrent hard-delete) rolls back the whole transaction and fails closed
        to /login?error=denied — no HTTP 500, cookies cleared, no session."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)

        resp, tracker = await self._run_callback_with_tracking_session(
            api_client, test_engine, monkeypatch, fail_on="login_events"
        )
        assert resp.status_code in (302, 307)  # NOT 500
        assert resp.headers["location"] == "http://localhost:4200/login?error=denied"
        assert "session" not in resp.cookies
        assert tracker.rollbacks == 1
        assert tracker.commits == 0
        events = (
            await db_session.execute(text("SELECT count(*) FROM login_events"))
        ).scalar_one()
        assert events == 0
        _assert_oauth_cookies_cleared(resp)

    @pytest.mark.asyncio
    async def test_logout_serialized_after_login_revokes_new_session(
        self, cookie_client, db_session, monkeypatch
    ):
        """A logout that commits AFTER a successful login still revokes the
        session the login just issued (single-transaction login invariant)."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)

        hs = await _handshake(cookie_client)
        await _seed_callback_cookies(cookie_client, hs)
        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await cookie_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        session_token = resp.cookies["session"]
        uid = (
            await db_session.execute(
                text("SELECT id FROM users WHERE google_id = :g"), {"g": _GOOGLE_SUB}
            )
        ).scalar_one()
        assert await _session_version(db_session, uid) == 1

        # The freshly issued session works...
        assert (
            await cookie_client.get("/api/auth/me", cookies={"session": session_token})
        ).status_code == 200

        # ...and a logout serialized after the login revokes exactly it.
        out = await cookie_client.post("/api/auth/logout", cookies={"session": session_token})
        assert out.status_code == 200
        assert await _session_version(db_session, uid) == 2
        replay = await cookie_client.get("/api/auth/me", cookies={"session": session_token})
        assert replay.status_code == 401


# ---------------------------------------------------------------------------
# Session revocation — session_version issuance & cookie validation
# ---------------------------------------------------------------------------


class TestSessionVersionIssuance:
    @pytest.mark.asyncio
    async def test_issued_session_jwt_contains_ver_and_iat(
        self, api_client, db_session, monkeypatch
    ):
        """The session cookie issued by the callback carries `ver` (the user's
        current session_version) and an `iat` claim."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        # Pre-approve the account so the callback issues a session cookie.
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)
        hs = await _handshake(api_client)
        await _seed_callback_cookies(api_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await api_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        session_token = resp.cookies["session"]
        claims = jwt.decode(
            session_token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
        assert claims["ver"] == 1
        assert isinstance(claims["iat"], (int, float))

    @pytest.mark.asyncio
    async def test_me_accepts_fresh_session_cookie(
        self, cookie_client, db_session, monkeypatch
    ):
        """End-to-end: callback login -> GET /api/auth/me with the issued cookie
        passes the ver check and returns 200."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        await _seed_user(db_session, google_id=_GOOGLE_SUB, email=_GOOGLE_EMAIL)
        hs = await _handshake(cookie_client)
        await _seed_callback_cookies(cookie_client, hs)

        token = _mint_id_token(nonce=hs["nonce"])
        _install_google_mock(monkeypatch, _make_handler(id_token=token))

        resp = await cookie_client.get(
            "/api/auth/google/callback",
            params={"code": "auth-code", "state": hs["state"]},
        )
        assert resp.status_code in (302, 307)
        assert "session" in resp.cookies

        me = await cookie_client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == _GOOGLE_EMAIL


class TestCookieVerValidation:
    """_load_cookie_user must reject missing, non-integer (incl. bool), or
    mismatched `ver` claims with HTTP 401 — on business routes AND the cookie
    break-glass admin path."""

    @pytest.mark.asyncio
    async def test_me_rejects_token_without_ver(self, cookie_client, db_session):
        uid = await _seed_user(db_session, google_id="ver-missing", email="vm@example.com")
        token = _mint_session_jwt(uid, include_ver=False)
        resp = await cookie_client.get("/api/auth/me", cookies={"session": token})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "bad_ver", [True, False, "1", 1.0, None], ids=["true", "false", "str", "float", "null"]
    )
    async def test_me_rejects_non_integer_ver(self, cookie_client, db_session, bad_ver):
        """bool is an int subclass in Python — ver=True/False must still be rejected."""
        uid = await _seed_user(db_session, google_id="ver-nonint", email="vni@example.com")
        token = _mint_session_jwt(uid, ver=bad_ver)
        resp = await cookie_client.get("/api/auth/me", cookies={"session": token})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_me_rejects_mismatched_ver(self, cookie_client, db_session):
        """A token whose ver lags the user's session_version is rejected (legacy
        tokens without a current ver can never bypass revocation)."""
        uid = await _seed_user(
            db_session, google_id="ver-mismatch", email="vmm@example.com", session_version=2
        )
        token = _mint_session_jwt(uid, ver=1)
        resp = await cookie_client.get("/api/auth/me", cookies={"session": token})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_admin_cookie_break_glass_rejects_mismatched_ver(
        self, cookie_client, db_session
    ):
        """The break-glass admin path validates ver too (require_any_admin ->
        _load_cookie_user)."""
        uid = await _seed_user(
            db_session,
            google_id="ver-admin-mm",
            email="vam@example.com",
            role="admin",
            session_version=3,
        )
        token = _mint_session_jwt(uid, ver=2)
        resp = await cookie_client.get("/api/admin/users", cookies={"session": token})
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_admin_cookie_break_glass_accepts_matching_ver(
        self, cookie_client, db_session
    ):
        uid = await _seed_user(
            db_session,
            google_id="ver-admin-ok",
            email="vak@example.com",
            role="admin",
            session_version=2,
        )
        token = _mint_session_jwt(uid, ver=2)
        resp = await cookie_client.get("/api/admin/users", cookies={"session": token})
        assert resp.status_code == 200


# ---------------------------------------------------------------------------
# Idempotent logout & server-side revocation
# ---------------------------------------------------------------------------


class TestLogoutHardening:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "cookie_case", ["missing", "garbage", "expired", "no_ver"], ids=["missing", "garbage", "expired", "no_ver"]
    )
    async def test_logout_always_200_and_clears_cookie(
        self, cookie_client, db_session, cookie_case
    ):
        """Logout without a valid matching session cookie still returns
        HTTP 200 {"ok": true} and clears the session cookie."""
        cookies = {}
        if cookie_case == "garbage":
            cookies = {"session": "not-a-jwt"}
        elif cookie_case == "expired":
            uid = await _seed_user(db_session, google_id="lo-exp", email="loe@example.com")
            cookies = {"session": _mint_session_jwt(uid, ver=1, expired=True)}
        elif cookie_case == "no_ver":
            uid = await _seed_user(db_session, google_id="lo-nover", email="lon@example.com")
            cookies = {"session": _mint_session_jwt(uid, include_ver=False)}

        resp = await cookie_client.post("/api/auth/logout", cookies=cookies)
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
        clearing = [h for h in resp.headers.get_list("set-cookie") if h.startswith("session=")]
        assert clearing, "session deletion cookie missing"
        assert "Max-Age=0" in clearing[0]

    @pytest.mark.asyncio
    async def test_logout_revokes_session_and_replay_is_rejected(
        self, cookie_client, db_session
    ):
        """Logout with a valid matching cookie increments session_version; a
        copied/stolen token from that session is rejected on the next request."""
        uid = await _seed_user(db_session, google_id="lo-revoke", email="lor@example.com")
        token = _mint_session_jwt(uid, ver=1)

        # Sanity: the token works before logout
        assert (await cookie_client.get("/api/auth/me", cookies={"session": token})).status_code == 200

        out = await cookie_client.post("/api/auth/logout", cookies={"session": token})
        assert out.status_code == 200
        assert await _session_version(db_session, uid) == 2

        # The very same cookie is now revoked server-side
        replay = await cookie_client.get("/api/auth/me", cookies={"session": token})
        assert replay.status_code == 401

    @pytest.mark.asyncio
    async def test_logout_with_stale_token_does_not_bump_newer_version(
        self, cookie_client, db_session
    ):
        """A token from an older session (ver lagging session_version) must not
        revoke a newer login: the conditional UPDATE matches no row."""
        uid = await _seed_user(
            db_session, google_id="lo-stale", email="los@example.com", session_version=5
        )
        stale_token = _mint_session_jwt(uid, ver=4)

        resp = await cookie_client.post("/api/auth/logout", cookies={"session": stale_token})
        assert resp.status_code == 200
        assert await _session_version(db_session, uid) == 5  # unchanged

    @pytest.mark.asyncio
    async def test_logout_with_unapproved_user_cookie_returns_200_and_clears(
        self, cookie_client, db_session
    ):
        """Logout never depends on get_current_user — even an unapproved user's
        valid token gets the idempotent 200 + cookie clear."""
        uid = await _seed_user(
            db_session, google_id="lo-unapproved", email="lou@example.com", approved=False
        )
        token = _mint_session_jwt(uid, ver=1)
        resp = await cookie_client.post("/api/auth/logout", cookies={"session": token})
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
        clearing = [h for h in resp.headers.get_list("set-cookie") if h.startswith("session=")]
        assert clearing and "Max-Age=0" in clearing[0]


# ---------------------------------------------------------------------------
# JWT configuration hardening
# ---------------------------------------------------------------------------


class TestJwtConfigHardening:
    def _settings(self, **overrides) -> Settings:
        base = {
            "GOOGLE_CLIENT_ID": "test-client-id",
            "GOOGLE_CLIENT_SECRET": "test-client-secret",
            "JWT_SECRET": "x" * 32,
        }
        base.update(overrides)
        return Settings(**base)

    def test_default_jwt_expire_days_is_14(self):
        assert self._settings().JWT_EXPIRE_DAYS == 14

    def test_jwt_secret_shorter_than_32_rejected(self):
        from pydantic_core import ValidationError

        with pytest.raises(ValidationError):
            self._settings(JWT_SECRET="short-but-not-empty")

    def test_jwt_secret_length_checked_after_stripping(self):
        from pydantic_core import ValidationError

        # 31 chars + trailing whitespace -> still only 31 after stripping
        with pytest.raises(ValidationError):
            self._settings(JWT_SECRET="y" * 31 + "  ")
        # exactly 32 chars after stripping is accepted
        assert self._settings(JWT_SECRET="z" * 32 + " ").JWT_SECRET.strip() == "z" * 32
