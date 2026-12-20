# 04 — Web Push TTL & Urgency Fix (PLAN-032)

Status: resolved
Route: Single ready ticket (Micro-Fix)
Owner: Marco
Reference: `docs/archive/PLAN_032_web_push_ttl.md`

## Context

`backend/app/notifications/web_push_plugin.py` called `pywebpush.webpush(...)` with default `ttl=0` and no `Urgency: high` header. FCM drops `ttl=0` notifications when the target Android device is in Doze mode despite returning HTTP 201.

## Acceptance Criteria

1. Set `ttl=86400` (`_PUSH_TTL_SECONDS`) and `headers={"Urgency": "high"}` (`_PUSH_HEADERS`) on the `webpush()` call in `backend/app/notifications/web_push_plugin.py`.
2. Add `test_send_passes_ttl_and_urgency_to_webpush` in `backend/tests/test_web_push_plugin.py` asserting `ttl` and `headers`.
3. Archive `docs/PLAN_032_web_push_ttl.md` into `docs/archive/`.
4. Independent `d2x-llm-proxy` review passes on the committed diff. (Note: local Docker Desktop is stopped; full Postgres-backed `pytest` runs in GitHub Actions CI on push.)
