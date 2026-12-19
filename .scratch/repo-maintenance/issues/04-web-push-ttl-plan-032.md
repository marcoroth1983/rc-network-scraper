# 04 — Web Push TTL & Urgency Fix (PLAN-032)

Status: open
Owner: Marco
Reference: `docs/PLAN_032_web_push_ttl.md`

## Context

`backend/app/notifications/web_push_plugin.py` calls `pywebpush.webpush(...)` with default `ttl=0` and no `Urgency: high` header. FCM drops `ttl=0` notifications when the target Android device is in Doze mode despite returning HTTP 201.

## Acceptance Criteria

1. Set `ttl=86400` and `headers={"Urgency": "high"}` on the `webpush()` call in `backend/app/notifications/web_push_plugin.py`.
2. Add/update unit tests in `backend/tests/test_web_push_plugin.py` asserting `ttl` and `headers`.
3. Archive `docs/PLAN_032_web_push_ttl.md` after delivery.
