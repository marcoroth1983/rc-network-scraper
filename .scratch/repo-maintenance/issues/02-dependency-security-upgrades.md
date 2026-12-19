# 02 — Dependency & Security Upgrades

Status: open
Route: Micro-Fix / single ready ticket
Owner: Marco

## Requirement

Resolve known security vulnerabilities in frontend dependencies and establish reproducible, production-clean dependency management for the Python backend. Consult `gpt-6.2-sol` (`consult` role) as advisor on tricky or breaking dependency decisions.

## Acceptance Criteria

1. Frontend: `npm ci` + `npm audit fix` resolves the 2 Critical (`vite`, `cross-spawn`) and 11 High (including production runtime `react-router`/`react-router-dom`) vulnerabilities (`0 critical`, `0 high` in `npm audit`).
2. Frontend: `npm run build` and `npm run lint` pass; `npx vitest run` introduces no new failures beyond the 8 pre-existing tracked failures.
3. Backend: `pytest` and `pytest-asyncio` are moved out of production `backend/requirements.txt` into `backend/requirements-dev.txt` so `backend/Dockerfile.prod` does not ship test tooling.
4. Backend: `backend/requirements.txt` has pinned/locked versions (or a verified lockfile) with no known Critical/High CVEs.
5. Verify whether `allowedHosts: ['rcn.stage.d2x-labs.de']` in `frontend/vite.config.ts` is safe/intentional after the Vite upgrade.
6. Independent `d2x-llm-proxy` review passes on the committed diff.
