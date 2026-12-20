# Limitations

Conscious deviations from the target vision, with justifications.

---

## PLZ: First GeoNames entry used for duplicate PLZ codes

**What:** The GeoNames `DE.txt` dataset contains multiple entries per PLZ (one PLZ can cover several districts/places). The seed script uses `ON CONFLICT (plz) DO NOTHING`, so only the first imported entry is stored.

**Why:** Acceptable approximation for Haversine distance calculation in a hobby project. Distance precision does not require the "best" coordinate per PLZ.

---

## Docker ports shifted due to host conflicts

**What:** The Docker Compose port mappings use non-standard ports:
- PostgreSQL: `5433:5432` (instead of `5432:5432`)
- Backend: `8002:8000` (instead of `8000:8000`)

**Why:** Ports 5432 and 8000 are occupied by another project (`tradecore`) on the development host. Container-internal communication is unaffected (uses Docker network hostnames).

**Note:** Adjust `docker-compose.yml` if deploying to a clean host or VPS where standard ports are available.

---

## Frontend uses React 19 / Vite 8 instead of plan-specified React 18 / Vite 5

**What:** `npm create vite@latest` installed the latest available versions: React 19.2, React Router 7.5, Vite 8.0, TypeScript 6.0. The plan specified React 18, Router 6, Vite 5.

**Why:** The `create vite` scaffolding tool always installs the latest stable versions. Downgrading would require manual version pinning. React 19 and Router 7 are fully backward-compatible with the `BrowserRouter`/`Routes`/`Route` API used in this project — no behavioral differences for our use case.

---

## Test database must be created manually before first test run

**What:** The integration tests connect to `rcscout_test` (separate from the dev DB `rcscout`). This database is not created automatically.

**Why:** Creating databases requires superuser privileges; the app user `rcscout` has only the privileges needed for `rcscout`. Manual one-time setup:

```bash
docker compose exec db psql -U rcscout -c "CREATE DATABASE rcscout_test;"
```

---

## eBay source: private seller filter not available

The eBay Browse API does not expose seller account type (Privatverkäufer vs.
Gewerblich). eBay listings are filtered to `conditionIds:3000` (Used) as a
best-effort proxy for private/used listings. After the first live run, inspect
the `seller` object in actual API responses — if `sellerAccountType` is
available, add a post-filter in `ebay_orchestrator._normalize_item()`.

---

## eBay source: LLM analysis quality

eBay `shortDescription` fields are typically short headlines (<200 chars),
unlike rc-network multi-paragraph posts. `model_type`/`model_subtype`
extraction quality may be lower for eBay listings. Mitigation: fetch the full
item via `get_item()` before analysis (future improvement).

---

## iOS Web Push requires PWA install

**What:** On iOS Safari, Web Push only works after the user adds the site to their Home Screen so it runs as a standalone PWA. In a regular Safari tab, `Notification.requestPermission()` is unavailable.

**Why:** Apple's policy since iOS 16.4 (March 2023). Cannot be worked around.

**Mitigation:** The frontend detects iOS-without-standalone and suppresses the push prompt. The InstallPrompt banner is shown first; once the user installs the PWA and reopens it, the push prompt becomes available.

---

## Favorites sweep always advances snapshots; opt-out events are not backfilled

**What:** The favorites status sweep (`app/notifications/fav_sweep.py`) always advances each favorite's `last_known_*` snapshot after a run, even for users whose `web_push_enabled` is currently `false`. Status changes (sold / price / deleted) that occur while a user has Web Push disabled are therefore detected against the (now-advanced) snapshot and are **not** delivered later when push is re-enabled — they are intentionally dropped, not queued.

**Why:** Deliberate decision, identical to the previous Telegram behavior. Keeping per-user pending event buffers would add state and complexity that a single-user hobby project does not need; the snapshot is the source of truth for "last seen state", independent of delivery preference.

---

## Standalone Admin Console retired — admin surface is the d2x-control-plane cockpit

**What:** The standalone Admin Console (`admin/`, subdomain `admin.rcn-scout.d2x-labs.de`, built in PLAN-034) was never deployed and has been **retired in PLAN-037** (2026-07-23). The `admin/` directory has been removed from the repo. The `admin.rcn-scout.d2x-labs.de` subdomain is not active.

**Why:** Decision 2026-07-17: admin + analytics is centralized in the **`d2x-control-plane` cockpit** (`admin.d2x-labs.de`), which serves all d2x apps. Deploying the standalone SPA would have been superseded immediately. Avoids one-admin-console-per-app.

**Current state (post PLAN-037):**
- The backend `/api/admin/*` endpoints (`backend/app/api/admin.py`) remain and are authenticated via RS256/JWKS JWT (PLAN-036 cockpit dual-auth) over the private `d2x-internal` Docker network.
- `COCKPIT_AUTH_ENABLED: "true"` and `COCKPIT_JWKS_URL` are set in `docker-compose.prod.yml`; the cookie break-glass path is preserved for future use.
- Production deploys only `db`, `backend`, and `nginx`.

---

## PLAN-021 boot-time model_type normalization removed (PLAN-039)

**What:** The boot-time `model_type`/`model_subtype` normalization block (lowercasing, vocabulary clamping) that ran on every startup since PLAN-021 was deleted together with the old `init_db()` DDL pile. Residual dirty values in the listings table are not re-clamped on boot anymore.

**Why:** Months of boot runs already normalized the data; the PLAN-038 strict LLM schema writes normalized values. A one-shot data migration for hypothetical residue is not worth the chain complexity at single-user scale.

---

## Alembic stamp bootstrap — residual risks (PLAN-039)

**What:** (a) Rolling back to a pre-PLAN-039 backend image after the stamp bootstrap recreates the legacy duplicate indexes (`ix_push_subscriptions_user`, `idx_login_events_*`) via the old `init_db()` raw SQL, and they persist (cosmetic — identical btree definitions; the next boot of the new code sits at head, so `0002` never re-cleans them). (b) The stamp bootstrap is not concurrency-safe — single-instance deployment assumption; a pg advisory lock is only needed at scale-out. (c) `alembic downgrade base` drops all tables as real DDL — on stamped databases (stamp ≠ applied 0001) that means data loss; downgrades are never to be run against `rcscout`.

**Why:** All three are accepted at hobby scale: single replica, single owner, downgrades are a scratch/test operation only.

---

## Web Push SSRF guard — DNS-rebinding TOCTOU accepted for allowlisted gateways

**What:** `_PublicPushSession` (`backend/app/notifications/web_push_plugin.py`) validates every Web Push endpoint against a strict HTTPS allowlist of official browser push gateways (`fcm.googleapis.com`, `updates.push.services.mozilla.com`, `*.push.apple.com`, `*.push.services.mozilla.com`, `*.notify.windows.com`), disables redirects (`allow_redirects=False`), and rejects non-global IPs via `socket.getaddrinfo()` before `requests.Session.send()`. It does not pin the resolved IP directly onto `urllib3`'s TCP socket (theoretical DNS-rebinding TOCTOU between preflight resolution and connect).

**Why:** Exploiting this would require compromised DNS for Google/Apple/Mozilla/Microsoft push gateways or compromised local container DNS, plus matching TLS certificates. Custom `urllib3` socket pinning or a dedicated egress proxy is unnecessary complexity for an invite-only hobby project (Human decision 2026-12-20).
