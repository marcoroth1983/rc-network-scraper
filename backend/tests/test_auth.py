"""Tests for the OIDC/PKCE Google login flow, callback hardening, and cookie helpers.

HTTP-seam tests exercise GET /api/auth/google and GET /api/auth/google/callback
against the ASGI app with mocked Google token + JWKS responses signed by a test
RSA keypair. No live external requests are made.
"""

from __future__ import annotations

import base64
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient
from sqlalchemy import text

import app.api.auth as auth_mod
from app.config import settings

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
    aud: str | None = None,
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
    auth_mod._GOOGLE_JWKS.update(keys=[], fetched=0.0)
    auth_mod._LAST_UNKNOWN_KID_FETCH = 0.0
    yield
    auth_mod._GOOGLE_JWKS.update(keys=[], fetched=0.0)
    auth_mod._LAST_UNKNOWN_KID_FETCH = 0.0


def _install_google_mock(monkeypatch, handler) -> list:
    """Patch httpx.AsyncClient so every client uses MockTransport(handler).

    Returns the list that accumulates (url, body) tuples for assertions.
    """
    requests: list[tuple[str, bytes]] = []
    real_client = httpx.AsyncClient

    def _wrapped_handler(request: httpx.Request) -> httpx.Response:
        requests.append((str(request.url), request.content))
        return handler(request)

    def factory(**kwargs):
        kwargs["transport"] = httpx.MockTransport(_wrapped_handler)
        return real_client(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return requests


def _make_handler(
    *,
    id_token: str | None = None,
    token_status: int = 200,
    token_exc: Exception | None = None,
    jwks_exc: Exception | None = None,
    jwks: dict | None = None,
) :
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == auth_mod._GOOGLE_TOKEN_URL:
            if token_exc is not None:
                raise token_exc
            body = {"id_token": id_token} if id_token is not None else {}
            return httpx.Response(token_status, json=body)
        if url == auth_mod._GOOGLE_JWKS_URL:
            if jwks_exc is not None:
                raise jwks_exc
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
        """Any missing handshake cookie fails closed — no token exchange happens."""
        monkeypatch.setattr(settings, "FRONTEND_URL", "http://localhost:4200")
        hs = await _handshake(api_client)
        api_client.cookies.clear()
        for name in ("oauth_state", "oauth_verifier", "oauth_nonce"):
            if name != missing_cookie:
                api_client.cookies.set(name, hs["cookies"][name], domain="test", path="/")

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
            {"exp_offset": -120},                        # expired
        ],
        ids=["wrong-iss", "wrong-aud", "expired"],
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