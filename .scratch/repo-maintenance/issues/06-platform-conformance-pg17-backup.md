# 06 — Platform Conformance: PostgreSQL 17 & Prod Backup Policy

Status: open
Owner: Marco
Reference: `d2x-platform/docs/PLATFORM.md` (v0.1)

## Context

`rcn-scraper` currently declares three deviations from `d2x-platform v0.1`:
- PostgreSQL 16 (`postgres:16-alpine`) instead of standard `postgres:17-alpine`
- 2-container shape (backend + separate nginx) instead of SPA baked into backend image
- No documented production backup policy in the repo

## Acceptance Criteria

1. Upgrade local and prod PostgreSQL to `postgres:17-alpine` (with dump/restore migration procedure for VPS `pgdata`).
2. Document the production backup policy (what, cadence, retention, restore test).
3. Update `docs/architektur.md` and `docs/limitations.md` conformance notes accordingly.
