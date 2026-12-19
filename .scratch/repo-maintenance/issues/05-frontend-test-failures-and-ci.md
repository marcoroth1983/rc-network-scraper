# 05 — Fix 8 Pre-Existing Frontend Tests & Add CI Test Workflow

Status: open
Owner: Marco

## Context

1. Eight frontend unit tests fail on `main` (tracked in `docs/backlog.md`):
   - `ListingDetailModal.test.tsx` (2)
   - `ScrapeLog.test.tsx` (5)
   - `DetailPage.test.tsx` (1)
2. `frontend/vite.config.ts` sets `test.globals: true`, which conflicted with the old `CLAUDE.md` rule requiring explicit Vitest imports (backlog `PLAN027-M1`). Decide and align.
3. `.github/workflows/deploy.yml` only builds/deploys on GitHub Release; there is no CI workflow running backend `pytest` or frontend `lint`/`build`/`vitest` on push/PR.

## Acceptance Criteria

1. Diagnose and fix (or legitimately update after root-cause check) all 8 failing frontend tests so `npx vitest run` exits 0.
2. Add a CI workflow running backend tests and frontend lint/typecheck/build/tests on push and pull requests.
