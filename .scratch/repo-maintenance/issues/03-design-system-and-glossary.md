# 03 — Establish `docs/design.md` and `REPO_GLOSSARY.md`

Status: resolved
Route: Single ready ticket
Owner: Marco

## Context

`setup-d2x-labs-repo` identified two missing mandatory repository documents:

1. `docs/design.md` — Extracted from shipped `frontend/` code (Mode A: Aurora Dark tokens, typography, radii, shadows, z-index layers, component inventory, patterns, maintenance rule) and approved by the Human on 2026-12-20.
2. `REPO_GLOSSARY.md` — Created single-context domain glossary grounded in `backend/` and `frontend/` models and routes.

## Acceptance Criteria

1. `docs/design.md` exists and `AGENTS.md` `## UI & design rules` declares `design system: docs/design.md` on its first content line.
2. `REPO_GLOSSARY.md` exists at repo root and is marked `*registered*` in `AGENTS.md`.
3. Independent `d2x-llm-proxy` review passes on the committed diff.
