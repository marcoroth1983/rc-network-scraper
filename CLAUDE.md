# RC-Markt Scout

> Every implementing Agent — native or proxy worker — reads the target repository's root `AGENTS.md` and every readable document registered in `## Repository document registry`, plus the applicable design system, before the first edit, whatever the ticket. A registered document that is missing or unreadable is a setup error; fix it before editing.

Canonical repository guide, document registry, and agent skill configuration live in `AGENTS.md`.

## Quick Reference

- **Invite-only hobby project:** Google-SSO login with admin approval whitelist (`role="member"` / `role="admin"`), public HTTPS at `rcn-scout.d2x-labs.de` behind Traefik.
- **Admin API dual-auth:** cookie session (break-glass) or d2x-control-plane cockpit RS256/JWKS assertion over `d2x-internal` (PLAN-036/037).
- **Stack:** Python 3.12+ / FastAPI / SQLAlchemy async / Alembic / PostgreSQL 16; React 19 / TypeScript / Vite 8 / Tailwind CSS 3 PWA.
- **Local tests:** `docker compose exec backend pytest tests/ -v` (backend) and `cd frontend && npx vitest run` (frontend; import Vitest utilities explicitly).
- **Issue tracker:** Local Markdown under `.scratch/` (see `docs/agents/issue-tracker.md`).
