# 01 — AI-Hero Workflow Setup & Docs Sync

Status: resolved
Route: Micro-Fix (repo workflow & documentation sync, no runtime code changes)
Owner: Marco

## Requirement

Convert `rcn-scraper` to the d2x AI-Hero engineering workflow (`setup-d2x-labs-repo`) using a local markdown issue tracker under `.scratch/`, update outdated project documentation so code and docs match, and archive completed/obsolete docs.

## Acceptance Criteria

1. Root `AGENTS.md` exists as the canonical repository guide with `## Agent skills` (Issue tracker + Domain docs; no triage labels), `## Repository document registry`, and `## UI & design rules` (honestly reflecting that `docs/design.md` is not yet created — no dangling reference).
2. Root `CLAUDE.md` is retained as the Claude entry point, carries the verbatim reading rule pointing at `AGENTS.md`, and corrects stale VPS/Vitest statements.
3. `docs/agents/issue-tracker.md` (local markdown under `.scratch/`) and `docs/agents/domain.md` (single-context) exist and all links resolve.
4. `docs/architektur.md`, `docs/definition.md`, and `docs/limitations.md` match current code (retired Admin Console removed from Tech Stack, public HTTPS + Google SSO deployment documented, `POST /api/scrape` async `202` + `get_current_user` reflected, actual API routes and project structure documented, false axios/React Query claim removed, `d2x-platform v0.1` conformance declared).
5. Completed/obsolete docs (`PLAN_038_llm_schema_scraper_fixes.md`, `REVIEW_038_llm_schema_scraper_fixes.md`, `admin_console_styleguide.md`, `mvp.md`, `mockup_022_filter_chips.html`, `mockup_login.html`) are moved to `docs/archive/`. `PLAN_032_web_push_ttl.md` remains active in `docs/`.
6. Local tasks for all identified follow-ups are maintained under `.scratch/repo-maintenance/issues/`.
7. Independent `d2x-llm-proxy` review passes on the committed diff (`0 CRITICAL`, `0 HIGH` on Standards and Requirements).
