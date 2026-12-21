# 08 — Fix VPS Deploy Healthcheck URL in `.github/workflows/deploy.yml`

Status: resolved
Route: Micro-Fix
Owner: Marco

## Requirement

Fix the post-deploy healthcheck in `.github/workflows/deploy.yml:96`, which failed on release `v2.12.0` (`curl: (7) Failed to connect to localhost port 80`) because the VPS routes traffic via Traefik HTTPS (`https://rcn-scout.d2x-labs.de`) and nothing listens on `localhost:80`.

## Acceptance Criteria

1. `.github/workflows/deploy.yml:96` checks `https://rcn-scout.d2x-labs.de/health` with `--fail --retry 3 --retry-delay 5 --retry-connrefused --max-time 10`.
2. Verified directly from inside the VPS (`deploy@152.53.238.3`): `curl --fail --max-time 10 -sS https://rcn-scout.d2x-labs.de/health` returns `{"status":"ok"}` (exit 0).
3. Independent `d2x-llm-proxy` review passes on the committed diff.
