# RC-Markt Scout — Architecture

> **Scope:** Personal hobby project, invite-only. Multiple authenticated users via
> Google SSO with an admin approval whitelist (no public signup). Public HTTPS
> deployment at `rcn-scout.d2x-labs.de` behind Traefik; all business routes require
> an approved session. Roles: `member` and `admin`.
>
> **Platform conformance:** `follows d2x-platform v0.1; deviations: PostgreSQL 16 (upgrade to 17 tracked), 2-container shape (backend + separate nginx), prod backup policy not yet documented`.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.12+, FastAPI |
| Scraping | httpx + BeautifulSoup4 + lxml (rc-network.de + eBay Browse API) |
| Database | PostgreSQL 16 (dev and prod, via Docker) |
| ORM | SQLAlchemy (async) |
| Migrations | Alembic (async env, run at startup via lifespan) |
| Geodata | `plz_geodata` DB table (seeded once from CSV) |
| Frontend (PWA) | React 19, TypeScript, Vite 8, Tailwind CSS 3, `vite-plugin-pwa` |
| Admin / Analytics | Central `d2x-control-plane` cockpit (`admin.d2x-labs.de`) calling `/api/admin/*` via RS256/JWKS JWT (standalone admin SPA retired in PLAN-037) |
| Deployment | VPS behind Traefik + Let's Encrypt (`rcn-scout.d2x-labs.de`) |

## Project Structure

```
rcn-scraper/
├── backend/
│   ├── alembic/                 # Versioned DB migrations (async env)
│   ├── app/
│   │   ├── main.py              # FastAPI app entry + lifespan (Alembic, scheduler, push)
│   │   ├── config.py            # Pydantic settings
│   │   ├── models.py            # SQLAlchemy ORM models
│   │   ├── db.py                # Async engine/session + Alembic startup runner
│   │   ├── security.py          # JWT session helpers + auth utilities
│   │   ├── cockpit_auth.py      # RS256/JWKS verifier for d2x-control-plane cockpit
│   │   ├── scrape_runner.py     # Background scrape job runner + in-memory log
│   │   ├── seed_plz.py          # One-time DE PLZ CSV → DB import
│   │   ├── seed_intl.py         # International PLZ seed
│   │   ├── analysis/            # OpenRouter LLM extractor + model cascade + vocabulary
│   │   ├── api/                 # routes.py, auth.py, admin.py, notifications.py, deps.py, schemas.py
│   │   ├── geo/                 # Haversine distance + PLZ/Nominatim lookup
│   │   ├── notifications/       # Notification registry, WebPushPlugin, fav_sweep, prefs
│   │   ├── scraper/             # rc-network crawler/parser + eBay client/orchestrator
│   │   └── services/            # Domain helpers (matcher, etc.)
│   ├── data/
│   │   └── plz_de.csv           # German PLZ geodata
│   ├── requirements.txt
│   └── tests/
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── sw.ts                # Custom Service Worker (Web Push + precache)
│   │   ├── api/                 # Fetch-based API client modules
│   │   ├── components/          # Cards, modals, filter bar, prompts
│   │   ├── hooks/               # Auth, listings, push hooks
│   │   ├── notifications/       # Web Push subscription helpers
│   │   ├── pages/               # Browse, Detail, Profile, Login pages
│   │   ├── types/
│   │   └── utils/
│   ├── package.json
│   └── vite.config.ts
├── docs/                        # Project docs + docs/agents/ + docs/archive/
├── .scratch/                    # Local Markdown issue tracker
├── AGENTS.md                    # Canonical repo guide & document registry
└── CLAUDE.md                    # Claude entry point (points to AGENTS.md)
```

## API Endpoints

All business endpoints require an approved user session (`get_current_user`); `/api/admin/*` requires `require_admin` (cookie session or cockpit RS256/JWKS JWT); `/api/auth/*` handles login/session lifecycle.

| Area | Endpoints |
|------|-----------|
| Listings | `GET /api/listings`, `GET /api/listings/by-author`, `GET /api/listings/{id}`, `GET /api/listings/{id}/comparables`, `PATCH /api/listings/{id}/sold`, `PATCH /api/listings/{id}/favorite` |
| Categories & Geo | `GET /api/categories`, `GET /api/geo/plz/{plz}` |
| Scrape | `POST /api/scrape` (202 async trigger, `get_current_user`), `GET /api/scrape/status`, `GET /api/scrape/log` |
| Favorites & Searches | `GET /api/favorites`, `GET/POST /api/searches`, `POST /api/searches/mark-viewed`, `PUT/PATCH/DELETE /api/searches/{id}` |
| Notifications (Web Push) | `GET /api/notifications/vapid-public-key`, `GET/POST /api/notifications/subscriptions`, `DELETE /api/notifications/subscriptions/{id}`, `GET/PUT /api/notifications/preferences` |
| Auth | `GET /api/auth/google`, `GET /api/auth/google/callback`, `GET /api/auth/me`, `POST /api/auth/logout` |
| Admin (`/api/admin/*`) | `GET /users`, `PATCH /users/{id}/approval`, `DELETE /users/{id}`, `GET /users/{id}/stats`, `GET /metrics/summary`, `GET /metrics/timeseries`, `GET /llm-models`, `POST /llm-models/refresh` |

### Query Parameters for `GET /api/listings`

- `plz` (string) — reference PLZ for distance calculation
- `max_distance` (int, km) — radius filter
- `sort` (enum: `distance`, `price`, `date`) — sort order
- `search` (string) — full-text search in title + description
- `page`, `per_page` — pagination

## Scraping Strategy

1. **Crawl phase:** Iterate over all 7 "Biete" categories sequentially; for each, paginate through overview pages collecting thread URLs and external IDs
2. **Parse phase:** For each new/updated thread, fetch detail page and extract structured fields; tag each listing with its source category
3. **Rate limiting:** 2 seconds between requests; no parallelism across categories (intentional — polite to the forum)
4. **Deduplication:** Use `external_id` (globally unique XenForo thread ID) as unique key; update existing records on re-scrape
5. **Incremental:** Stop-early per category when a full overview page contains only known IDs (listings are newest-first); hard cap of 40 pages per category
6. **Sold recheck:** Phase 2 re-fetches the 250 oldest non-sold listings per hourly run to detect sold status
7. **Outdated retention (Phase 3):** Listings with `posted_at` older than 8 weeks are marked `is_outdated = TRUE` instead of being deleted — history is preserved. The `GET /api/listings` default hides both sold and outdated rows; two independent query params (`show_outdated`, `only_sold`) opt into each group. `GET /api/favorites` is unaffected — pinned listings always appear regardless of status.

## Geodata

- Source: OpenGeoDB or GeoNames — free CSV with German PLZ, city name, latitude, longitude
- Imported once into a `plz_geodata` table via a seed script (`python -m app.seed_plz`)
- Lookup at scrape/query time via simple DB query (`SELECT lat, lon FROM plz_geodata WHERE plz = ?`)
- No in-memory loading — at 500ms+ between scrape requests, DB lookup latency is irrelevant
- Haversine formula for distance calculation (sufficient accuracy for this use case)

## Frontend Patterns

- Single-page PWA with React Router v7
- Client-side PLZ and UI preferences stored in localStorage
- API calls via native `fetch` (`src/api/`) and custom React hooks (`src/hooks/`)
- Responsive card grid layout (mobile-first)
- Auth-gated SPA — unauthenticated users hit `/login` (Google SSO redirect); the `useAuth` hook gates all routes
- Admin functions are accessed via the central **d2x-control-plane cockpit** (`admin.d2x-labs.de`) — the PWA does not expose `/admin` or `/admin/users` (removed PLAN-034; standalone SPA retired PLAN-037)

## Auth & Admin

- **Login:** Google OpenID Connect — Authorization Code Flow with PKCE (`S256`) and `nonce`; handshake state (`oauth_state`, `oauth_verifier`, `oauth_nonce`) lives in HttpOnly `SameSite=Lax` cookies (300 s TTL). The callback `/api/auth/google/callback` verifies Google's `id_token` against Google's cached JWKS (RS256, `iss`/`aud`/`exp`/constant-time `nonce`, non-empty `sub`/`email`, strict `email_verified === true`), upserts the user by `google_id`, gates on an `is_approved` whitelist flag, and issues a JWT session cookie carrying `ver` (the user's `session_version`) and `iat`. Unapproved users are redirected to `/login?error=not_approved` (no email in the URL). Any Google network, JWKS, token, verification, or DB-conflict failure fails closed to `/login?error=denied`. 2FA is enforced at the Google-account level (no app-side TOTP).
- **Server-side session revocation:** Every cookie-authenticated request (`get_current_user` and the cookie break-glass admin path) rejects tokens whose `ver` claim is missing, non-integer, or different from `users.session_version` (HTTP 401). `POST /api/auth/logout` is idempotent: it always clears the `session` cookie and returns 200 `{"ok": true}` (even for missing/expired/invalid cookies), and — when a valid, non-expired token with integer `sub`/`ver` is present — atomically increments `users.session_version` only while the stored version still matches, so stolen tokens die immediately and stale tokens cannot revoke newer logins. Session JWTs default to 14 days; `JWT_SECRET` must be at least 32 characters (startup validation).
- **Roles:** `member` (read-only browsing + saved searches/favorites/push) and `admin`. `require_admin` guards every `/api/admin/*` endpoint.
- **Admin endpoints:** `GET /admin/users`, `PATCH /admin/users/{id}/approval`, `DELETE /admin/users/{id}` (DSGVO hard-delete — cascades to saved searches, favorites, push subscriptions, login events; self-deletion blocked), `GET /admin/users/{id}/stats`, `GET /admin/metrics/summary`, `GET /admin/metrics/timeseries`, plus LLM cascade management.
- **Telemetry:** `login_events` table records one row per successful approved login (backend-only, no external analytics). The "Aktiv (7/30 T)" metric is derived from `users.last_seen_at`, which is updated on every authenticated API call (`/api/auth/me`) — so it approximates users who made API requests in the window, not raw login counts (those come from `login_events`).
- **Cockpit auth (PLAN-036/PLAN-037):** The d2x-control-plane cockpit authenticates to `/api/admin/*` via RS256/JWKS JWT (`COCKPIT_AUTH_ENABLED=true`, `COCKPIT_JWKS_URL=https://admin.d2x-labs.de/.well-known/jwks.json`) over the private `d2x-internal` Docker network. The session cookie break-glass path is preserved. `COOKIE_DOMAIN` and `ADMIN_URL` have been removed from the backend env (standalone console retired). Session cookie in dev remains host-only.

## Test Strategy

- **Backend:** pytest (async), focused on parser (known HTML fixtures), geo calculations, and the admin API. Admin tests use the `admin_client` fixture (seeds an `admin` role, yields `(client, admin_id)`) and `authenticated_client` (member role). No live external requests.
- **Frontend:** Vitest + React Testing Library for component tests. Import Vitest utilities explicitly (`import { describe, it, expect, vi } from 'vitest'`) — `frontend/vite.config.ts` currently still sets `test.globals: true` (alignment tracked in `.scratch/repo-maintenance/issues/05-frontend-test-failures-and-ci.md`).
- **Integration:** Scraper tests against saved HTML snapshots (no live requests in CI).

## Deployment (VPS)

- Docker Compose (`docker-compose.prod.yml`): `db` (PostgreSQL 16) + `backend` (FastAPI/uvicorn) + `nginx` (serves built PWA + proxies `/api/*` to backend).
- In-process APScheduler runs periodic scrape, LLM analysis, and favorites sweep jobs.
- Public HTTPS via Traefik + Let's Encrypt at `rcn-scout.d2x-labs.de`; access is protected by Google OAuth2 + `is_approved` whitelist.
- Backend and DB sit on the private `default` network (never exposed directly); `backend` also joins `d2x-internal` so the central `d2x-control-plane` cockpit can reach `/api/admin/*`.
- Releases deploy via GitHub Actions (`.github/workflows/deploy.yml`) on published GitHub Releases, pinning both images to the short commit SHA (`IMAGE_TAG`).

## Ähnliche Inserate (Vergleichs-Popup)

`GET /api/listings/{id}/comparables` liefert bis zu 30 Inserate gleicher Kategorie, gefiltert nach harten Attributen — `model_type`, `model_subtype`, `drive_type` (strikt, falls am Base gesetzt; Kandidaten mit NULL werden toleriert) und `wingspan_mm` ±25 % (ebenfalls NULL-tolerant). Sold + outdated Inserate werden eingeschlossen. Keine Median-/Similarity-Bewertung mehr — rein kategoriale Filterung.

## Notification Channel (Web Push)

`app/notifications/registry.py` holds a singleton `notification_registry`. Plugins implement `NotificationPlugin` (`is_configured()` + `send(MatchResult)`). `WebPushPlugin` is the sole delivery plugin (plus `LogPlugin`); it is registered in `app/main.py:lifespan()` when VAPID is configured. A shared helper `send_web_push_to_user(user_id, payload)` (in `web_push_plugin.py`) owns the per-subscription send loop, 404/410 stale-subscription garbage collection (scoped by `user_id`), and the per-delivered `last_used_at` bump. Both the plugin and the favorites status sweep (`app/notifications/fav_sweep.py`, scheduled every `FAV_SWEEP_INTERVAL_MIN` minutes) use this helper.

Subscriptions live in `push_subscriptions` (multi-device, `ON DELETE CASCADE` on the user). Per-user opt-in is `user_notification_prefs.web_push_enabled`, served via `GET/PUT /api/notifications/preferences` (the single source of truth). The frontend uses `vite-plugin-pwa` in `injectManifest` mode with a custom `src/sw.ts` (built to `dist/sw.js`, served `Cache-Control: no-cache` by `nginx.conf`) handling `push` + `notificationclick` (with an open-redirect-safe URL guard) and a `SKIP_WAITING` message. The frontend fetches the VAPID public key at runtime from `GET /api/notifications/vapid-public-key` (no build-time arg). `index.html` is also served no-cache so redeploys are discovered.

Telegram was fully removed in PLAN-027 (modules, routes, settings, the `telegram_link_tokens` table, and the `users.telegram_chat_id`/`telegram_linked_at` columns).

## Database Migrations (Alembic)

Schema changes go through versioned migrations in `backend/alembic/versions/` — not through boot-time DDL. Baseline `0001` captures the full schema including the raw-SQL-managed objects (`llm_models`, `user_notification_prefs`, the `user_favorites` snapshot columns); `0002` converges legacy index names (drops the redundant `create_all` duplicates, renames the `logged_in_at` index).

- On startup, `app/db.py:init_db()` runs `alembic upgrade head` inside the FastAPI lifespan; a failed migration aborts the boot (loud instead of silent drift).
- Pre-Alembic databases are auto-detected (sentinel triple `listings.is_outdated` + `user_notification_prefs.web_push_enabled` + `login_events.user_id`) and stamped at `0001`, then upgraded — no manual step on existing environments.
- Drift guard: `tests/test_db_migrations.py` fails whenever `models.py` changes without a migration; the raw-SQL tables' exact structure (columns, types, indexes, prefs FK cascade) is asserted there too.
- Alembic replaces the ORM `create_all` path entirely; geodata seeding stays manual (`python -m app.seed_plz`, `python -m app.seed_intl`).
- Owner role promotion stays boot-time — user rows only exist after the first OAuth login.
- `alembic downgrade base` drops all tables as real DDL — downgrades are for scratch/test databases only, never against a real database.
