# 05 — Fix 8 Pre-Existing Frontend Tests & Add CI Test Workflow

Status: resolved
Route: Single ready ticket
Owner: Marco

## Context

1. Eight frontend unit tests failed on `main`:
   - `ScrapeLog.test.tsx` (5): `ScrapeLog` gained an admin-only role guard (`useAuth()`), but the test never mocked `useAuth`. Fixed by mocking an admin user and adding a 6th test verifying non-admin renders `null`.
   - `ListingDetailModal.test.tsx` (2): Cases 3 & 4 clicked a removed `Schließen` button instead of triggering the modal's actual `Escape` key handler (`ListingDetailModal.tsx:48-55`). Fixed to dispatch `Escape` keydown.
   - `DetailPage.test.tsx` (1): Case 16 asserted the removed `lg:grid-cols-12` class instead of the current responsive `sm:flex-row` / `sm:w-2/5` hero layout. Updated to assert the actual layout.
2. Added `.github/workflows/ci.yml` running backend `pytest` (with `postgres:16-alpine` service) and frontend `npm run build` + `npx vitest run` on push to `main` and pull requests.
3. Note: `frontend/vite.config.ts` still keeps `test.globals: true` (non-blocking; all tests use explicit Vitest imports) and 2 pre-existing ESLint errors (`ConfirmDialog.tsx:263`, `useListings.ts:33`) remain out of scope for this ticket.

## Acceptance Criteria

1. All frontend tests pass (`19 passed (19)`, `131 passed (131)`) and `npm run build` (`tsc -b && vite build`) passes.
2. `.github/workflows/ci.yml` runs backend tests and frontend build/tests on push and pull requests.
3. Independent `d2x-llm-proxy` review passes on the committed diff.
