# 02 — Dependency & Security Upgrades

Status: resolved
Route: Micro-Fix / single ready ticket
Owner: Marco
Advisor: `gpt-6.2-sol` (`d2x-llm-proxy run --role consult`, run `20261220-005024-148877`)

## Requirement

Resolve known security vulnerabilities in frontend dependencies and remove test tooling from the production backend image, consulting `gpt-6.2-sol` on tricky upgrade/pinning decisions.

## Acceptance Criteria

1. Frontend: `npm ci` + `npm audit fix` + `npm update brace-expansion` resolves all Critical and High vulnerabilities (`0 critical`, `0 high` in `npm audit`; `0 vulnerabilities` in `npm audit --omit=dev`).
2. Frontend: TypeScript build (`npm run build`) succeeds after removing the obsolete `unstable_mask` field from the 3 `Location` test mocks affected by `react-router-dom` 7.18.8; the 3 modified test files pass; no new Vitest regressions beyond the 8 pre-existing failures.
3. Backend: `pytest` and `pytest-asyncio` are moved out of production `backend/requirements.txt` into `backend/requirements-dev.txt` (installed by `backend/Dockerfile`, excluded from `backend/Dockerfile.prod`).
4. Backend full lockfile/pinning is deliberately split into `.scratch/repo-maintenance/issues/07-backend-requirements-lock-from-prod.md` per Sol's advice (must capture baseline from the running prod image and verify with Postgres-backed `pytest` rather than blindly compiling unbounded `>=` ranges across major versions without Docker).
5. Remaining 4 moderate build-time-only advisories (`glob`/`minimatch` under `vite-plugin-pwa@1.3.0 -> workbox-build@7.4.1`: `GHSA-3g3m-2fjr-6pw4`, `GHSA-c6wh-w8c3-cv3g`, `GHSA-g3hv-75wg-m249`, `GHSA-c859-jr93-m5j4`) are accepted without downgrading `vite-plugin-pwa` to `1.1.0`; revisit when upstream `workbox-build` ships a compatible fix.
6. `frontend/vite.config.ts` `allowedHosts: ['rcn.stage.d2x-labs.de']` is left untouched (deliberate WIP commit `3351081`) and flagged to the Human for confirmation.
7. Independent `d2x-llm-proxy` review passes on the committed diff.
