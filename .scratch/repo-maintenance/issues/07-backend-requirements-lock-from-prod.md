# 07 — Backend Requirements Lockfile from Prod Baseline

Status: resolved
Route: Single ready ticket
Owner: Marco
Source: `gpt-6.2-sol` advisor consultation (`20261220-005024-148877`)

## Summary

1. Captured the exact package baseline from the live production backend container on the VPS (`152.53.238.3`, `/opt/rcn-scout/docker-compose.prod.yml`) via `pip freeze`.
2. Created `backend/requirements.in` with bounded direct runtime dependencies.
3. Compiled fully pinned `backend/requirements.txt` (59 packages for Python 3.12 `x86_64-unknown-linux-gnu`) constrained to the live production baseline plus `alembic==1.20.1` (`mako==1.4.3`, `markupsafe==3.0.4`) resolved against `sqlalchemy==2.0.51`.
4. Pinned `backend/requirements-dev.txt` (`-r requirements.txt` + `pytest==9.1.1`, `pytest-asyncio==1.4.0` and their 4 transitive dependencies from prod).
5. Full Postgres-backed `pytest` verification runs in GitHub Actions CI (`.github/workflows/ci.yml`) on push.

## Acceptance Criteria

1. `backend/requirements.in` defines direct runtime dependencies with safe major bounds.
2. `backend/requirements.txt` pins every runtime package and transitive dependency to exact versions (`==`) matching the live production baseline + Alembic, with no test tooling (`pytest`) included.
3. `backend/requirements-dev.txt` pins `pytest` and `pytest-asyncio` on top of `-r requirements.txt`.
4. Independent `d2x-llm-proxy` review passes on the committed diff.
