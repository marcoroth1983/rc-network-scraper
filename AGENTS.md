# RC-Markt Scout

Personal hobby project (invite-only) — scrapes RC model listings from rc-network.de (and eBay), enriches with geodata and LLM analysis, and displays them in a Kleinanzeigen-style PWA with distance filtering, favorites, saved searches, and Web Push alerts.

## Key Facts

- **Invite-only hobby project** — Google-SSO login with admin approval whitelist (`is_approved`), roles `member` and `admin`, no public signup.
- **Admin API accepts two auth paths:** cookie session (break-glass) or d2x-control-plane cockpit RS256/JWKS JWT assertion over the private `d2x-internal` Docker network (PLAN-036/037).
- **VPS deployment:** public HTTPS (`rcn-scout.d2x-labs.de`) behind Traefik + Let's Encrypt; all business routes require an approved session.
- **Keep it simple** — no enterprise patterns, no over-engineering.
- **Platform conformance:** `follows d2x-platform v0.1; deviations: PostgreSQL 16 (upgrade to 17 tracked in .scratch/repo-maintenance/issues/06-platform-conformance-pg17-backup.md), 2-container shape (backend + separate nginx), prod backup policy not yet documented`.

## Tech Stack

- Backend: Python 3.12+, FastAPI, SQLAlchemy (async), Alembic (startup migrations)
- Database: PostgreSQL 16 (Docker, dev and prod)
- Scraping: httpx + BeautifulSoup4 + lxml
- Geodata: `plz_geodata` DB table (seeded from CSV, not loaded in-memory)
- Frontend (PWA): React 19, TypeScript, Vite 8, Tailwind CSS 3, `vite-plugin-pwa`
- Admin / Analytics: Central `d2x-control-plane` cockpit (`admin.d2x-labs.de`) via `/api/admin/*`

## VPS Access (Staging / Prod)

```bash
# SSH
ssh -i ~/.ssh/id_netcup_mro deploy@152.53.238.3

# Logs
ssh -i ~/.ssh/id_netcup_mro deploy@152.53.238.3 \
  "docker compose -f /opt/rcn-scout/docker-compose.prod.yml logs --tail=150 backend"

# Container status
ssh -i ~/.ssh/id_netcup_mro deploy@152.53.238.3 "docker ps"
```

Full infrastructure reference (all servers, SSH keys, domains): `INFRASTRUCTURE.md` at the workspace root.

> If SSH times out: fail2ban may have banned the current IP. Unban via Netcup SCP Console
> (https://www.servercontrolpanel.de) or run `sudo fail2ban-client set sshd unbanip <ip>` on the VPS.

## Development

```bash
docker compose up --build -d                 # Start PostgreSQL + backend
docker compose exec backend pytest tests/ -v # Run backend tests
```

## Guidelines

- Auth layers exist: Google-SSO for users, role-based admin (`role="admin"`), cockpit RS256/JWKS for server-to-server admin calls.
- Prefer simple solutions over configurable/extensible ones.
- Rate-limit scraping (respectful delay between requests).
- Tests use saved HTML fixtures — no live external requests.
- Frontend tests: import Vitest utilities explicitly (`import { describe, it, expect, vi } from 'vitest'`) even though `frontend/vite.config.ts` currently sets `test.globals: true` (alignment tracked in `.scratch/repo-maintenance/issues/05-frontend-test-failures-and-ci.md`).

## UI & design rules

Undecided — `docs/design.md` does not exist yet (the PWA has user-facing UI, so `OFF — no UI` is not applicable). Before any user-facing UI change, run `d2x-labs-design-system` in extract-then-confirm mode with the Human to produce `docs/design.md` and replace this line with `design system: docs/design.md` (tracked in `.scratch/repo-maintenance/issues/03-design-system-and-glossary.md`).

## Agent skills

### Issue tracker

Local Markdown under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context (`REPO_GLOSSARY.md` + `docs/adr/`). See `docs/agents/domain.md`.

## Repository document registry

Every implementing Agent — native or proxy worker — reads the target repository's root `AGENTS.md` and every readable document registered in `## Repository document registry`, plus the applicable design system, before the first edit, whatever the ticket. A registered document that is missing or unreadable is a setup error; fix it before editing.

Before the first edit, every implementing Agent reads the target root
`AGENTS.md`, the registered repository documents and applicable design system.
A planned or missing mandatory document blocks implementation. Explicit
inapplicable and not-yet-adopted declarations carry no reading requirement.

### Project documents

- `docs/definition.md` — what & why: vision, features, scope, entities *registered*
- `docs/architektur.md` — how: stack, structure, patterns, test strategy *registered*
- `docs/limitations.md` — conscious deviations and justifications *registered*

### Design system reference

See the root `## UI & design rules` declaration.

### Coding standards

- `docs/REPO_CODING_STANDARDS.md` — durable project rules *not yet adopted (as of 2026-12-20)*

### Domain vocabulary

- `REPO_GLOSSARY.md` — single-context domain glossary *missing — setup error*
