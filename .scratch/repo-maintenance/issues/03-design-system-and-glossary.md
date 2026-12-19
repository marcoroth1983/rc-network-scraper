# 03 — Establish `docs/design.md` and `REPO_GLOSSARY.md`

Status: open
Owner: Marco

## Context

`setup-d2x-labs-repo` identified two missing mandatory repository documents:

1. `docs/design.md` — The app has a user-facing PWA (`frontend/`), so UI work requires a binding design system declaration (`design system: docs/design.md`). Run `d2x-labs-design-system` in extract-then-confirm mode with the Human to produce `docs/design.md` and update `## UI & design rules` in `AGENTS.md`.
2. `REPO_GLOSSARY.md` — Currently recorded as *missing — setup error* in `AGENTS.md`. Run `/domain-modeling` with the Human to establish the canonical domain glossary and update the registry status to *registered*.

## Acceptance Criteria

1. `docs/design.md` exists and is confirmed by the Human; `AGENTS.md` `## UI & design rules` declares `design system: docs/design.md`.
2. `REPO_GLOSSARY.md` exists at repo root and is marked *registered* in `AGENTS.md`.
