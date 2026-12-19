# 07 — Backend Requirements Lockfile from Prod Baseline

Status: open
Owner: Marco
Source: `gpt-6.2-sol` advisor consultation (`20261220-005024-148877`)

## Context

`backend/requirements.txt` currently uses unbounded `>=` ranges (e.g. `openai>=1.40`, `lxml>=5.0`, `python-dateutil>=2.9`, `fastapi>=0.115`, `sqlalchemy[asyncio]>=2.0`). Blindly compiling from these ranges without running the Postgres-backed test suite would jump across major versions (`openai` 1→3, `lxml` 5→6, `python-dateutil` 2.9→4.0, `sqlalchemy` 2.0→2.1, `fastapi` 0.115→0.168).

## Plan (per Sol advisor)

1. Capture the exact package versions from the currently running production backend image (identified by tag/digest on the VPS) as the baseline.
2. Introduce `backend/requirements.in` (human-maintained direct deps) and compile a fully pinned `backend/requirements.txt` (runtime lock) + `backend/requirements-dev.txt` (`-r requirements.txt` + pinned `pytest`/`pytest-asyncio`).
3. Audit the locked runtime dependency tree for CVEs (`pip-audit`).
4. Before releasing any major/minor upgrades, run the full Docker + Postgres test suite and explicitly verify:
   - `openai`: `backend/app/analysis/extractor.py` (`AsyncOpenAI` -> `beta.chat.completions.parse` + `chat.completions.create` with mocked HTTP, not only mocked client methods)
   - `lxml` & `python-dateutil`: `backend/app/scraper/{crawler,parser}.py` HTML fixtures, timezones, invalid dates
   - `pywebpush` & `PyJWT`: `web_push_plugin.py` (VAPID + 404/410 GC) and `security.py` / `cockpit_auth.py` (session JWT + RS256/JWKS)
   - `fastapi`, `sqlalchemy`, `alembic`: startup `init_db()` migration on fresh and existing Postgres DBs
