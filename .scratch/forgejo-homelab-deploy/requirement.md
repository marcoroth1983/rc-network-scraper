# Requirement: Forgejo Homelab Stage Deploy Pipeline (Micro-Fix)

**Route:** Micro-Fix (CI workflow + `.gitattributes` line-ending guard; no app code, schema, contract, or permission changes)
**Base SHA:** `53d7ac3bdcaccff5b9cec3f882d62bdb28ded0c8`

## Goal
Automatically deploy `main` to the homelab test server (CT 9500 `webdev`, `192.168.2.183:4200` / `rcn.stage.d2x-labs.de`) via Forgejo Actions on CT 9850 (`runs-on: webdev-deploy`) using the existing `deploy.sh` contract, while keeping GitHub Actions CI and release-triggered VPS production deploys unchanged.

## Acceptance Criteria
- [ ] `.forgejo/workflows/homelab.yml` triggers on `push` to `main`, runs on `webdev-deploy` (host-mode runner CT 9850), serializes overlapping deploys (`concurrency: { group: homelab, cancel-in-progress: false }`, `timeout-minutes: 15`), checks out the repo, verifies `deploy.sh` syntax, and runs `./deploy.sh`.
- [ ] `.gitattributes` enforces `text eol=lf` for `*.sh` (including `deploy.sh`), and `deploy.sh` is normalized to LF-only in Git so Linux runners never fail on CRLF shebangs.
- [ ] Focused checks pass: YAML parses cleanly, `deploy.sh` contains zero `\r` bytes and passes `bash -n`, and `git status` is clean after commit.
