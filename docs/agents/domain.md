# Domain Docs

How the engineering skills should consume this repo's domain documentation when exploring the codebase.

## Before exploring, read these

- The root `AGENTS.md` `## Repository document registry` section: it names every required glossary and its status. Follow it, not a hardcoded filename.
- **`REPO_GLOSSARY.md`** at the repo root — the single-context entry point.
- **`docs/adr/`**: read ADRs that touch the area you're about to work in (if present).

A planned or missing mandatory glossary blocks implementation. Report the registered path and resolve it through repository setup or domain modeling.

## File structure

Single-context repo:

```
/
├── REPO_GLOSSARY.md
├── docs/adr/
│   └── 0001-<decision>.md
├── backend/
└── frontend/
```

Legacy `GLOSSARY.md` paths are migration residue: if you find one that the registry does not name, report it to the user instead of reading it as current vocabulary.

A registered or mandatory glossary that is missing or unreadable blocks implementation. Report its path. Proceed with an absent glossary only where the repository explicitly declares it inapplicable.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in the registered glossary. Don't drift to synonyms the glossary explicitly avoids.

If the concept you need isn't in the glossary yet, that's a signal: either you're inventing language the project doesn't use (reconsider) or there's a real gap (note it for `/domain-modeling`).

## Flag ADR conflicts

If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

> _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
