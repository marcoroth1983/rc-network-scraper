"""WebPushPlugin + shared send helper — delivers payloads as Web Push notifications."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

import requests
from pywebpush import WebPushException, webpush
from sqlalchemy import text

from app.config import settings
from app.db import AsyncSessionLocal
from app.notifications import prefs as prefs_module
from app.notifications.base import MatchResult, NotificationPlugin

logger = logging.getLogger(__name__)

# Web Push delivery tuning. ttl=0 (pywebpush default) tells the push service to
# deliver instantly or discard — a sleeping device (Android Doze) never receives
# it. A 24h TTL lets FCM buffer and deliver on wake; high urgency asks FCM to
# wake the device promptly for these user-facing notifications.
_PUSH_TTL_SECONDS = 86400
_PUSH_HEADERS = {"Urgency": "high"}

_ALLOWED_PUSH_EXACT_HOSTS = frozenset({
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
})
_ALLOWED_PUSH_HOST_SUFFIXES = (
    ".push.apple.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
)


def validate_web_push_endpoint(endpoint: str) -> str:
    """Validate that a Web Push endpoint targets a known public browser push gateway."""
    if not endpoint or len(endpoint) > 2048:
        raise ValueError("Web Push endpoint must be between 1 and 2048 characters")
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError("Web Push endpoint must be an https:// URL with a hostname")
    if parsed.username or parsed.password:
        raise ValueError("Web Push endpoint must not contain credentials")
    host = parsed.hostname.lower().rstrip(".")
    if host in _ALLOWED_PUSH_EXACT_HOSTS or any(
        host.endswith(suffix) and len(host) > len(suffix)
        for suffix in _ALLOWED_PUSH_HOST_SUFFIXES
    ):
        return endpoint
    raise ValueError("Web Push endpoint host is not an allowed public push service")


class _PublicPushSession(requests.Session):
    """Outbound requests.Session that disables redirects and blocks non-public IPs."""

    def send(self, request, **kwargs):  # type: ignore[override]
        url = request.url or ""
        validate_web_push_endpoint(url)
        parsed = urlparse(url)
        host = parsed.hostname or ""
        port = parsed.port or 443
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        if not infos:
            raise ValueError(f"Web Push host did not resolve: {host}")
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise ValueError(f"Web Push host resolved to non-public IP: {ip}")
        kwargs["allow_redirects"] = False
        return super().send(request, **kwargs)


@dataclass(frozen=True)
class _Subscription:
    id: int
    endpoint: str
    p256dh: str
    auth: str


async def send_web_push_to_user(user_id: int, payload: dict) -> bool:
    """Send `payload` (dict with title/body/url/tag) to every push_subscription of `user_id`.

    Garbage-collects 404/410 (Gone/Not Found) subscriptions and bumps last_used_at
    only for subscriptions that actually delivered. Returns True if at least one
    delivery succeeded. VAPID config is the caller's responsibility (checked via
    settings.web_push_enabled before calling).
    """
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT id, endpoint, p256dh, auth FROM push_subscriptions "
                    "WHERE user_id = :uid"
                ),
                {"uid": user_id},
            )
        ).all()
    subs = [_Subscription(r[0], r[1], r[2], r[3]) for r in rows]
    if not subs:
        return False

    data = json.dumps(payload)
    succeeded_ids: list[int] = []
    stale_ids: list[int] = []
    with _PublicPushSession() as push_session:
        for sub in subs:
            try:
                validate_web_push_endpoint(sub.endpoint)
            except ValueError as exc:
                logger.warning("web_push: refusing unsafe stored endpoint sub_id=%d: %s", sub.id, exc)
                continue
            try:
                await asyncio.to_thread(
                    webpush,
                    subscription_info={
                        "endpoint": sub.endpoint,
                        "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
                    },
                    data=data,
                    vapid_private_key=settings.VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": settings.VAPID_SUBJECT},
                    ttl=_PUSH_TTL_SECONDS,
                    headers=_PUSH_HEADERS,
                    requests_session=push_session,
                )
                succeeded_ids.append(sub.id)
            except WebPushException as exc:
                status = getattr(exc.response, "status_code", None) if exc.response else None
                if status in (404, 410):
                    stale_ids.append(sub.id)
                    logger.info("web_push: stale subscription id=%d (status=%s) — removing", sub.id, status)
                else:
                    logger.warning("web_push: send failed sub_id=%d status=%s err=%s", sub.id, status, exc)
            except ValueError as exc:
                logger.warning("web_push: blocked outbound push sub_id=%d: %s", sub.id, exc)

    if stale_ids:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("DELETE FROM push_subscriptions WHERE user_id = :uid AND id = ANY(:ids)"),
                {"uid": user_id, "ids": stale_ids},
            )
            await session.commit()

    if succeeded_ids:
        async with AsyncSessionLocal() as session:
            await session.execute(
                text("UPDATE push_subscriptions SET last_used_at = now() WHERE id = ANY(:ids)"),
                {"ids": succeeded_ids},
            )
            await session.commit()

    return bool(succeeded_ids)


def _build_search_payload(match: MatchResult) -> dict:
    top = match.new_listing_titles[:3]
    body_lines = list(top)
    if match.total_new > len(top):
        body_lines.append(f"… und {match.total_new - len(top)} weitere")
    return {
        "title": f"Neue Treffer: {match.search_name}",
        "body": "\n".join(body_lines),
        "url": f"/?saved_search={match.saved_search_id}",
        "tag": f"saved-search-{match.saved_search_id}",
    }


class WebPushPlugin(NotificationPlugin):
    """Sends a SavedSearch digest to every push_subscription belonging to the user."""

    async def is_configured(self) -> bool:
        return settings.web_push_enabled

    async def send(self, match: MatchResult) -> bool:
        p = await prefs_module.get_prefs(match.user_id)
        if not p.web_push_enabled or not p.new_search_results:
            logger.info(
                "web_push.plugin: search_id=%d user_id=%d skipped (pref off)",
                match.saved_search_id, match.user_id,
            )
            return False
        ok = await send_web_push_to_user(match.user_id, _build_search_payload(match))
        if not ok:
            logger.info(
                "web_push.plugin: search_id=%d user_id=%d no delivery (no subs or all failed)",
                match.saved_search_id, match.user_id,
            )
        return ok
