# Review — PLAN_039 Alembic Migrations

Plan: [`PLAN_039_alembic_migrations.md`](PLAN_039_alembic_migrations.md)

_Reviews append here, newest last. The plan file carries no review content._

## Plan Review — cycle 1
<!-- dglabs-agent-review-plan — 2026-11-08 -->

Reviewer: dglabs-plan-reviewer. All claims verified against the working tree (db.py, main.py, models.py, conftest.py, test files, config.py, requirements.txt, Dockerfiles, compose files, deploy.sh, docs/).
AI-Review Pass 2: **unavailable** — `zai-review --focus all --scope plan` returned `providerUsed: "unavailable"` (proxy + gemini chain failed; gemini exited 130, OAuth cancelled). Not retried per protocol. All findings below are `[Agent]` / `[Pass-0]`.

### Self-Review Gate (Pass 0)
- [x] 1. Placeholder scan — `grep -nE "TODO|FIXME|XXX|TBD|<placeholder>"` on the plan body: 0 matches.
- [x] 2. Dropped-field orphan scan — no identifier is renamed mid-plan; `init_db` name/signature deliberately kept; deleted imports (`text`, `AsyncSessionLocal` in main.py) verified unused elsewhere in main.py (grep: only PLAN-021 block, lines 26/29/110/112).
- [x] 3. Line-anchor freshness — all anchors checked against live files: db.py:18-334, main.py:26/29/37-38/108-182, models.py:104, db.py:164-183/184-194/195-206/278-281/282-285/299-302/305-308, test_db_migrations.py:32, test_analysis_db.py:38-57, test_scheduler.py:29 all accurate. One nit: `conftest.py:22-26` (plan line 47) — actual `_TEST_DB_URL` definition is conftest.py:25-28.
- [x] 4. Test-count consistency — plan claims no test counts. N/A.
- [x] 5. Deleted-class caller check — nothing deleted by symbol; PLAN-021 block removal leaves no dangling callers (verified: `text`/`AsyncSessionLocal` in main.py used only inside the deleted block).
- [ ] 6. Mirror-reference verification — **FAIL**: the hand-patch DDL claims to mirror `db.py:164-183` verbatim but omits the `is_active` column (db.py:181-183). See BLOCKING-1.
- [ ] 7. Convention contradictions across tasks — **FAIL**: three internal contradictions (stamp-vs-0002, init_db-probe-vs-conftest-URL, drift-guard-vs-non-ORM-objects). See BLOCKING-2/3/4.
- [x] 8. Reachability — all module/package edges exist and are legal:

| task | lands in | must call | edge legal? |
|---|---|---|---|
| 1 | backend/ (dev image, bind mount `./backend:/app`) | pip/alembic inside `docker compose build`; `alembic init -t async` in CWD `/app` | legal |
| 2 | backend/alembic/versions/ | alembic CLI + asyncpg to scratch DB `db:5432/rcscout_fresh`; env.py imports `app.models` (prepend_sys_path=.) | legal |
| 3 | backend/app/db.py | `alembic.command`/`alembic.config` (added to requirements in Task 1), `app.config.settings` | legal |
| 4 | backend/tests/ | `app.db.init_db`, `alembic.autogenerate.compare_metadata`, `alembic.runtime.migration.MigrationContext` | legal |
| 5 | docs/, CHANGELOG.md | — | legal |

Gate result: 2/8 checks failed → below the 3-failure abort threshold; Pass 1/2 proceeded.

### Structural Checklist (Pass 1.A)
- [x] Required sections present (Goal/Context, Breaking Changes, Steps, Verification, doc-update task)
- [x] Step status markers — every task carries `[ ]`
- [x] Step granularity — all tasks within limits (max 3-4 files each, no oversized task); explicit `Depends on:` chains
- [x] Test files named per step (Task 4: conftest.py, test_db_migrations.py, test_analysis_db.py)
- [x] Breaking changes marked Yes with recovery notes
- [x] BREAK markers: zero — judged correct. Task 5 is already gated on Human confirmation; the homelab deploy in Verification uses the existing idempotent `deploy.sh` (verified: `deploy.sh` at repo root, non-interactive, health-checked). No new decision point warrants a BREAK.

### Verified claims (orchestrator's checklist)
1. Callers: db.py:18-334 `init_db` ✓; main.py:37-38 ✓; test_db_migrations.py:32 ✓ (calls `init_db()`); test_analysis_db.py:44-49 engine-swap ✓; test_scheduler.py:29 `patch("app.db.init_db", AsyncMock)` ✓ — name/signature preservation is sound (lifespan imports `init_db` at call time, main.py:37).
2. Non-ORM objects: `llm_models` + `ix_llm_models_position` db.py:164-183 ✓ **but** the plan's baseline DDL omits `is_active` (BLOCKING-1); `user_notification_prefs` db.py:184-194 + `web_push_enabled` db.py:282-285 ✓ (fav_indicator correctly absent — dropped at db.py:261-263); the three `last_known_*` columns db.py:195-206 ✓ (only the three survivors — `last_known_price_indicator` dropped at db.py:257-259).
3. Index drift: `ix_push_subscriptions_user` db.py:278-281 ✓; `idx_login_events_logged_in_at` db.py:299-302 ✓; `idx_login_events_user_id` db.py:305-308 ✓; models.py:104-106 `logged_in_at` has no `index=True` today ✓; `user_id` columns have `index=True` (models.py:102, 178) → ORM names `ix_*_user_id` ✓. Migration 0002's `ALTER INDEX IF EXISTS ... RENAME TO` is valid PostgreSQL. Renames correct — but see BLOCKING-2: they never execute on pre-Alembic DBs.
4. Runner design: `to_regclass('alembic_version')` probe + sentinel `listings.is_outdated` + `asyncio.to_thread(command.upgrade)` — sound. The async template's `run_migrations_online` calls `asyncio.run(...)`, which raises inside the running uvicorn loop; the `to_thread` wrapper is the correct and standard fix. Sanity-checked ✓. The failure modes of the sentinel design (fresh DB → upgrade; stale pre-chain DB → loud failure instead of mis-stamp) are correctly reasoned.
5. conftest fixture shape: current session `test_engine` fixture is conftest.py:37-95; the replaced block ("# Drop and recreate all tables" … last CREATE INDEX before `yield`) is conftest.py:44-91 ✓. But see BLOCKING-3 (engine mismatch).
6. Deployment: `deploy.sh` unchanged ✓ (verified verbatim); `docker-compose.ct.yml` only overrides ports/restart ✓; dev Dockerfile bind-mounts via compose `./backend:/app` ✓; `backend/Dockerfile.prod` does `COPY . .` → `alembic/` + `alembic.ini` ship ✓.
7. Path resolution: `backend/Dockerfile`/`Dockerfile.prod` `WORKDIR /app`; db.py at `/app/app/db.py` → `parent.parent / "alembic.ini"` = `/app/alembic.ini` ✓; compose `DATABASE_URL` points at `db:5432/rcscout` ✓. CLI correctness: `alembic init -t async alembic` creates `alembic/` + `alembic.ini` in CWD (`/app`, bind-mounted into the repo) ✓; `docker compose exec -e TEST_DATABASE_URL=...` passes the env var ✓; `--rev-id` + `file_template` yield `0001_baseline_schema.py` ✓; env.py only imports `app.config.settings` when TEST_DATABASE_URL is unset ✓.

### BLOCKING

1. **BLOCKING** [Pass-0/Agent] — `PLAN_039.md:234-250` vs `backend/app/db.py:181-183` — Baseline `llm_models` DDL omits the `is_active` column. db.py adds `is_active BOOLEAN NOT NULL DEFAULT TRUE` (PLAN-018), inside the very range the plan cites as "verbatim" mirror source (db.py:164-183, plan lines 64/222). Live consumers: `app/analysis/model_cascade.py:71` (`WHERE is_active = TRUE` — runs in every cascade load, i.e. every analysis cycle) and `app/api/admin.py:103,120,122` (admin LLM model list). Every database built from the chain — the conftest test DB (Task 4), the scratch DB (Task 2 Step 6), the fresh-DB verification (step 6), any real fresh install — lacks the column → `UndefinedColumnError` at runtime and failing tests on first run. Fix: add `sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true"))` to the `llm_models` op.create_table (downgrade only drops the table — fine as-is).

2. **BLOCKING** [Agent] — `PLAN_039.md:370-372, 398-400` vs `PLAN_039.md:9, 279-299` — Stamp-to-head skips migration 0002, so the legacy-index renames never execute on pre-Alembic DBs (local dev, homelab CT, prod). `_stamp_head()` = `command.stamp(cfg, "head")` records revision 0002 without running it; 0001/0002 only ever execute on fresh databases, where 0002's `ALTER INDEX IF EXISTS ... RENAME` is a no-op. Consequences: (a) the plan's own Architecture claim ("`0002` aligns legacy index names on pre-Alembic DBs", line 9) and 0002's leading comment ("Pre-Alembic databases carry init_db's custom index names. Rename them ...") are false as implemented; (b) Task 2 Step 6's acceptance criterion (plan line 310) is unsatisfiable — `diff docs/scratch/dev.sql docs/scratch/fresh.sql` permanently shows the three index-name diffs (dev keeps `ix_push_subscriptions_user`, `idx_login_events_*`), so the executor either loops forever or loosens the baseline, which the plan forbids; (c) the next `alembic revision --autogenerate` against a stamped dev DB emits spurious drop/create-index churn. Fix: in the pre-Alembic branch, stamp at `0001` (`command.stamp(cfg, "0001")`) and then `_upgrade_head()` — 0002's idempotent renames then actually converge every environment on the canonical names and Step 6 becomes reachable. (Alternative: keep stamp-at-head and delete 0002 plus all convergence claims — but that contradicts the plan's stated goal.)

3. **BLOCKING** [Agent] — `PLAN_039.md:374-377, 408-413` vs `PLAN_039.md:446-462`, `backend/app/config.py:32`, `backend/tests/conftest.py:25-28` — Engine mismatch: `init_db()`'s probes and the promotion UPDATE run on the module-global `engine` (bound to `settings.DATABASE_URL` = dev DB `rcscout`), while `command.upgrade`'s URL is resolved by env.py from `TEST_DATABASE_URL` (test DB `rcscout_test`). conftest (Task 4 Step 1) never patches `app.db.engine` — the plan deletes the existing guard pattern (`monkeypatch.setattr(db_module, "engine", test_engine)` at test_db_migrations.py:24 and the engine-swap at test_analysis_db.py:44-49) without replacing it. Failure mode during implementation (Task 4 runs pytest before Verification step 1 ever boots the new backend): the dev DB is still pre-Alembic → `_has_alembic_version_table()` false → sentinel found on the **dev** DB → `_stamp_head()` **stamps the developer's dev DB as a side effect of running pytest**, while the freshly dropped test DB receives no schema → every integration test fails with missing relations. Even in the happy path (dev already stamped) the promotion UPDATE targets the dev DB from inside tests. Fix: resolve the URL inside `init_db()` exactly like env.py (`os.environ.get("TEST_DATABASE_URL") or settings.DATABASE_URL`) and build the probe/promotion engine from that URL (or accept an explicit engine parameter); conftest's `os.environ["TEST_DATABASE_URL"] = test_db_url` before `await init_db()` then suffices.

4. **BLOCKING** [Agent] — `PLAN_039.md:466-495` — The drift guard `assert diffs == []` fails by design against the plan's own baseline. `alembic.autogenerate.compare_metadata` reports database objects absent from the metadata as `remove_table` / `remove_column` / `remove_index` directives. The baseline (Task 2) deliberately creates objects that are not in `Base.metadata`: tables `llm_models`, `user_notification_prefs`, index `ix_llm_models_position`, and the three `user_favorites.last_known_*` columns. The test as written therefore fails on its first run against a correct chain. Fix: pass an `include_object` filter into the `MigrationContext.configure` opts that excludes exactly the hand-managed objects listed above (and only those, so genuine drift still trips the guard), e.g. return False for `type_ == "table" and name in {"llm_models", "user_notification_prefs"}` and for `type_ == "column" and obj.table.name == "user_favorites" and name.startswith("last_known_")`.

### EMPFOHLEN

1. **EMPFOHLEN** [Agent] — `backend/tests/conftest.py:40` — After replacing the schema-rebuild block (plan lines 444-464), the fixture-local `from app.models import Base` becomes unused → lint failure (F401). Add "also delete the now-unused Base import at conftest.py:40" to Task 4 Step 1.
2. **EMPFOHLEN** [Agent] — `PLAN_039.md:567` — Verification step 6 expects "all 12 tables + alembic_version". Actual count: 11 application tables (9 ORM + `llm_models` + `user_notification_prefs`) + `alembic_version` = 12 rows in `\dt`. Reword to avoid implying 13.
3. **EMPFOHLEN** [Agent] — `PLAN_039.md:222` — Mirror citation "DDL mirrors `db.py:130-137, 164-194` verbatim" is misleading: db.py:130-137 is the raw `user_favorites` CREATE TABLE (an ORM table — autogenerate covers it; the actually-mirrored add_columns live at db.py:195-206), and 164-194 stops before `web_push_enabled` (db.py:282-285). Cite 195-206, 164-183, 184-194, 282-285 so the executor knows the full source set — this range error is what let `is_active` slip (BLOCKING-1).
4. **EMPFOHLEN** [Agent] — `PLAN_039.md:301-310` vs `backend/app/db.py:139` — Pre-enumerate expected residual drifts for the Step 6 reconciliation loop, e.g. the extra index `ix_user_favorites_user_id` (raw-SQL only; the ORM has just the composite PK). A known-diffs list stops the executor from "fixing" the wrong side and makes the acceptance criterion objectively checkable.

### NIT

1. **NIT** [Pass-0] — `PLAN_039.md:47` — `conftest.py:22-26` → actual `_TEST_DB_URL` block is conftest.py:25-28.
2. **NIT** [Pass-0] — `PLAN_039.md:23` vs `:422` — the pile is cited as `db.py:18-334` in Context and `db.py:23-334` in Task 3. Pick one (18-334 is the function).
3. **NIT** [Agent] — `PLAN_039.md:32` vs `backend/app/analysis/extractor.py:250` — extractor.py mentions `llm_models` in a docstring only, no raw SQL; drop it from the "all raw SQL" consumer list.
4. **NIT** [Agent] — `PLAN_039.md:102` — `script_location = alembic` resolves against the process CWD, not the ini location. It works for every documented invocation (WORKDIR `/app` in both Dockerfiles), but `script_location = %(here)s/alembic` would make `Config(str(_ALEMBIC_INI))` robust against any future non-`/app` CWD.

### Verdict
REVISE — the architecture and deployment reasoning are sound and nearly all code references verify, but four blocking defects must be fixed before implementation: missing `is_active` in the baseline (runtime breakage on every fresh DB); stamp-to-head skipping 0002 (index renames never run on existing DBs, Step 6 acceptance unreachable); init_db probing/stamping the wrong database under the test harness; and a drift guard that fails on its own baseline (missing `include_object` filter).

## Plan Review — cycle 2
<!-- dglabs-agent-review-plan — 2026-11-08 -->

Reviewer: dglabs-plan-reviewer. Re-verified the revised plan against the working tree (same file set as cycle 1).
AI-Review Pass 2: **unavailable again** — `zai-review --focus all --scope plan` returned `providerUsed: "unavailable"` (identical gemini OAuth cancellation as cycle 1, proxy also down). Single attempt per protocol; no retry. All findings below are `[Agent]` / `[Pass-0]`.

### Cycle-1 fix verification
- **BLOCKING-1 FIXED** — `is_active` present in the `llm_models` hand-patch (plan line 254, `server_default=sa.text("true")` matches db.py:181-183 `DEFAULT TRUE`); DDL source citation corrected (line 225); consumer list corrected in Context (line 32).
- **BLOCKING-2 FIXED** — `_stamp_then_upgrade()` (plan lines 397-404) stamps at `0001` then upgrades, so 0002's `ALTER INDEX ... RENAME` genuinely executes on pre-Alembic DBs. Architecture (line 9), index-drift policy (line 47), log message (line 440), verification expectations (lines 603, 629) and the new CT index-convergence check (lines 632-636) are all consistent with the mechanism. Step 6 acceptance now enumerates exactly the 3 expected legacy-index diffs (lines 327-330) — reachable and correct.
- **BLOCKING-3 FIXED** — `_resolved_database_url()` (plan lines 387-389) with a dedicated short-lived `probe_engine` (lines 422-456, disposed in `finally`); precedence identical to env.py. Traced the pytest path: DROP SCHEMA → no `alembic_version` → no sentinel → `upgrade head` via env.py against the test DB; the dev DB is never probed, stamped, or promoted from tests. conftest sets the env var before `await init_db()` (line 498).
- **BLOCKING-4 FIXED** — `include_object` filter (plan lines 527-547) excludes exactly the hand-managed objects. Table-level exclusion also suppresses `llm_models`/`user_notification_prefs` indexes (alembic filters tables before comparing their columns/indexes — the plan's comment at lines 528-530 is accurate); `opts={"include_object": ...}` is the documented `MigrationContext.configure` form. Verified no remaining diff source between the chain-built test DB and `Base.metadata` (ORM indexes incl. the new `ix_login_events_logged_in_at`, named unique constraint `uq_search_listing`, unnamed FKs compared by column sets — all consistent).
- **EMPFOHLEN 1-4 and NIT 1-4 from cycle 1: FIXED** — conftest Base-import note (line 507), 12-rows rewording (lines 641-643, arithmetic now correct), source citations (line 225), `ix_user_favorites_user_id` enumerated as 4th hand-managed object (lines 35, 45, 237, 537), conftest.py:25-28 anchor (line 49), db.py:18-334 harmonized (lines 23, 465), extractor dropped from Context (line 32; residual at line 66 → NIT-2), `script_location = %(here)s/alembic` (line 103).
- **Task 2 Step 6 rewrite** (structural, order-insensitive `information_schema`/`pg_indexes`/`pg_constraint` diff): queries are valid PostgreSQL, exclude `alembic_version` in all three, `ORDER BY 1,2` sorts by output columns correctly. Sound replacement for the pg_dump text diff.

### Self-Review Gate (Pass 0)
- [x] 1. Placeholder scan — 0 matches in the revised plan body.
- [x] 2. Dropped-field orphan scan — `_stamp_head` gone; old pg_dump commands and `fresh.sql`/`dev.sql` artifacts gone (only the explanatory mention at line 309 remains, intentionally).
- [x] 3. Line-anchor freshness — all anchors re-checked, including the new ones: db.py:138-140 (`ix_user_favorites_user_id`), db.py:164-183 incl. is_active, db.py:195-206, conftest.py:25-28, conftest.py:40, models.py:104, main.py:26/29/37-38/108-182, test file refs. All accurate.
- [x] 4. Test-count consistency — no counts claimed. N/A.
- [x] 5. Deleted-class caller check — unchanged deletions from cycle 1, still clean (no dangling callers).
- [x] 6. Mirror-reference verification — hand-patch DDL now matches db.py verbatim for all four object groups (llm_models incl. `is_active`, user_notification_prefs incl. `web_push_enabled`, three `last_known_*` columns, `ix_user_favorites_user_id`).
- [ ] 7. Convention contradictions across tasks — **FAIL (one leak)**: Breaking Changes item 4 (line 17) still describes the OLD mechanism ("auto-**stamped** to head on first boot") that cycle-1 BLOCKING-2 removed — see BLOCKING below. Secondary: Pre-Write Scan line 66 vs Context line 32 (extractor.py) — NIT-2.
- [x] 8. Reachability — no new dependency edges; `probe_engine` uses `create_async_engine` (already imported). Same table as cycle 1, all legal.

Gate result: 1/8 checks failed → below the abort threshold; Pass 1 complete.

### Structural Checklist (Pass 1.A)
- [x] Required sections present
- [x] Step status markers — every task `[ ]`
- [x] Step granularity / explicit `Depends on:` chains
- [x] Test files named per step
- [x] Breaking changes marked Yes with recovery notes
- [x] BREAK markers: zero — still correct (Task 5 gated on Human confirmation; deploy via existing idempotent script)

### BLOCKING (cycle 2)

1. **BLOCKING** [Pass-0/Agent] — `PLAN_039.md:17` vs `PLAN_039.md:9, 397-404` — Breaking Changes item 4 still says pre-Alembic databases "are auto-**stamped** to head on first boot" — the exact mechanism cycle-1 BLOCKING-2 removed. The implemented mechanism stamps at `0001` and upgrades, i.e. 0002's `ALTER INDEX ... RENAME` executes as automatic DDL against dev/CT/prod at first boot. Breaking Changes is the section the Human relies on to answer "what runs against my databases on the next boot" — as written it claims no migration DDL runs, which is false and is the same risk class the fix was about. One-line fix: "are stamped at `0001` and then upgraded on first boot — 0002's index renames run as DDL; schema state is otherwise untouched". Also align the shorthands at lines 647/660/662 ("auto-stamps", "stamp-bootstrap", "stamped on existing environments") to the same mechanism while at it.

### EMPFOHLEN (cycle 2)

1. **EMPFOHLEN** [Agent] — `PLAN_039.md:487-505` vs `backend/tests/conftest.py:42` — Replacement-anchor ambiguity in Task 4 Step 1: the instruction anchors the replacement at the `# Drop and recreate all tables` comment (conftest.py:44), but the snippet itself starts with `engine = create_async_engine(test_db_url, echo=False)` — a duplicate of conftest.py:42, which lies *outside* the anchored block. Followed literally this leaves a redundant second engine assignment. Anchor the replacement at the existing engine-creation line (conftest.py:42), or drop the first line from the snippet.
2. **EMPFOHLEN** [Agent] — `PLAN_039.md:314` — The `_COLS` structural diff omits `character_maximum_length` / `numeric_precision` / `numeric_scale`: `VARCHAR(50)` vs `VARCHAR(100)` and `NUMERIC(10,2)` vs `NUMERIC(9,2)` compare equal (both render as "character varying" / "numeric"). The cycle-1 pg_dump diff did surface lengths. Spot-checks found no current drift (ALTER lengths in db.py match models.py for manufacturer/model_name/model_type/model_subtype/completeness/drive_type/category/source/role), so this is hardening, not a known defect — but the acceptance claim "cols diff empty → schemas identical" is stronger than the query proves. Add the three modifiers to the tuple.
3. **EMPFOHLEN** [Agent] — `PLAN_039.md:617` — Verification step 4 says data-intact counts are "capture[d] before Task 5 starts" — Task 5 runs *after* the whole Verification phase, i.e. after the migration has already booted in step 1. A post-migration snapshot cannot prove data survived the migration. Capture the baseline before step 1 (before the first boot of the new backend), as step 5 correctly does for the CT ("capture before deploy").

### NIT (cycle 2)

1. **NIT** [Pass-0] — `PLAN_039.md:15, 59` — Two dangling "Task 7" references (limitations.md note; CHANGELOG closure) — the plan has Tasks 1-5; both mean Task 5. (Present since cycle 1; missed there.)
2. **NIT** [Pass-0] — `PLAN_039.md:66` — Pre-Write Scan still lists `extractor.py` among "raw-SQL consumers" of `llm_models`; the corrected Context (line 32) dropped it (docstring-only mention). Align line 66.

### Verdict
REVISE — all four cycle-1 blockers are correctly and completely fixed and the Step 6 rewrite is sound, but one stale sentence in Breaking Changes re-describes the old stamp-to-head mechanism (precisely the defect cycle-1 BLOCKING-2 fixed) and must be re-worded before approval; the three EMPFOHLEN items (replacement anchor, type-modifier coverage, baseline-capture timing) and two NITs are small, localized fixes that can ride along in the same pass.

## Plan Review — cycle 3
<!-- dglabs-agent-review-plan — 2026-11-08 -->

Reviewer: dglabs-plan-reviewer. Re-verified the revised plan; code files unchanged since cycle 1, so line anchors against the working tree carry over.
AI-Review Pass 2: **unavailable (third consecutive time)** — same `providerUsed: "unavailable"`, identical gemini OAuth cancellation, proxy down. Single attempt per protocol. Findings below are `[Agent]` / `[Pass-0]`. (For future cycles: the gemini CLI needs an interactive re-auth by the Human before Pass 2 can contribute.)

### Cycle-2 fix verification
- **Cycle-2 BLOCKING FIXED** — Breaking Changes item 4 (plan line 17) now reads "stamped at `0001` and then upgraded on first boot ... `0002`'s index renames run as real DDL against them; schema state is otherwise untouched" — consistent with Architecture (line 9), Task 3 (`_stamp_then_upgrade`, lines 397-404) and the index-drift policy (line 47). The aligned shorthands check out: prod note (line 652, full mechanism + sharpened risk wording "stamping would skip the missing columns"), Task 5 arch section (line 665, "stamp-at-0001-then-upgrade ... `upgrade head` for fresh DBs"), CHANGELOG wording (line 667). The remaining "auto-stamps on next release boot" at line 54 is a harmless summary (no mechanism claim) above the fully-specified line 652 — not a contradiction.
- **EMPFOHLEN-1 FIXED** — Task 4 Step 1 snippet no longer starts with the engine-creation line; the new prose (line 505) explicitly anchors the replacement at the `# Drop and recreate all tables` comment and states that `conftest.py:42` stays. The unused-Base-import note (conftest.py:40) is retained.
- **EMPFOHLEN-2 FIXED** — `_COLS` (plan line 314) now includes `character_maximum_length` / `numeric_precision` / `numeric_scale` (coalesced text casts, valid SQL); acceptance note (line 329) updated to match.
- **EMPFOHLEN-3 FIXED** — Verification gained step 0 (lines 598-603): local-dev listings/llm_models counts and the CT listings count captured BEFORE the first boot, with the correct rationale; step 4 (line 622) and step 5 (line 635) compare against the step-0 baseline. Quoting of the nested ssh/exec -T psql command is valid.
- **NIT-1 FIXED** — both "Task 7" references now say Task 5 (lines 15, 59).
- **NIT-2 FIXED** — Pre-Write Scan (line 66) now lists `model_cascade.py`, `admin.py`, `db.py` with the parenthetical "extractor.py mentions llm_models in a docstring only" — consistent with Context line 32.

### Self-Review Gate (Pass 0)
- [x] 1. Placeholder scan — 0 matches.
- [x] 2. Dropped-field orphan scan — no identifier renamed this cycle; conftest snippet's removed first line leaves no dangling reference (line 505 covers the anchor explicitly).
- [x] 3. Line-anchor freshness — all anchors re-checked; code files unchanged since cycle 1, plan-side anchors (conftest.py:42, conftest.py:40, db.py ranges, models.py:104, main.py lines) still accurate.
- [x] 4. Test-count consistency — no counts claimed. N/A.
- [x] 5. Deleted-class caller check — unchanged from cycle 2, clean.
- [x] 6. Mirror-reference verification — unchanged from cycle 2, hand-patch DDL matches db.py for all four object groups.
- [x] 7. Convention contradictions across tasks — **PASS for the first time**: `grep` for the old contract shapes ("stamped to head", "stamps them to head", "to head on first boot", `_stamp_head`, "Task 7") returns zero matches; every stamp mention (lines 9, 17, 47, 397-404, 416, 440, 652, 665, 667) describes the same stamp-at-0001-then-upgrade mechanism.
- [x] 8. Reachability — no new edges; unchanged table from cycle 1.

Gate result: 8/8 checks pass.

### Structural Checklist (Pass 1.A)
- [x] Required sections present
- [x] Step status markers — every task `[ ]`
- [x] Step granularity / explicit `Depends on:` chains
- [x] Test files named per step
- [x] Breaking changes marked Yes with recovery notes (now with the accurate bootstrap mechanism)
- [x] BREAK markers: zero — still correct (Task 5 gated on Human confirmation; deploy via existing idempotent script)

### BLOCKING (cycle 3)
None.

### EMPFOHLEN (cycle 3)
None.

### NIT (cycle 3)
None.

### Verdict
APPROVED — all findings from cycles 1-2 are fixed and verified against the codebase, the Pass-0 gate passes 8/8 for the first time (including the convention-contradiction check that caught the cycle-2 leak), the migration/bootstrap design is internally consistent end-to-end (Context, Breaking Changes, Tasks 2-4, Verification, Task 5 doc content), and the verification section now proves data intactness with correctly-timed baselines. Ready for execution via dglabs-executing-plans. Residual note only: AI cross-review never ran (provider unavailable in all three cycles); the plan's logic was agent-verified against the actual code instead.

## Code Review — python, cycle 1
<!-- dglabs-agent-review-python — 2026-11-08 -->

**Files Reviewed:** backend/requirements.txt, backend/alembic.ini, backend/alembic/README, backend/alembic/env.py, backend/alembic/script.py.mako, backend/alembic/versions/0001_baseline_schema.py, backend/alembic/versions/0002_align_legacy_index_names.py, backend/app/db.py, backend/app/main.py, backend/app/models.py, backend/tests/conftest.py, backend/tests/test_db_migrations.py, backend/tests/test_analysis_db.py, docs/PLAN_039_alembic_migrations.md (Dok-Updates 0002-Korrektur, Statusmarker)
**AI-Review (zai-review):** unavailable — `providerUsed: "unavailable"` (proxy down; gemini-Fallback exit 130, OAuth-Abbruch). Ein Versuch, kein Retry gemäß Protokoll. Alle Findings = [Agent].
**Verdict:** BLOCKING

Vorab: Der Forward-Pfad ist sauber. Scaffolding, Baseline-`0001` (inkl. aller vier Non-ORM-Objektgruppen), die evidenzbasierte `0002`-Korrektur, der Runner (`probe_engine` statt Modul-Engine, Stamp-0001-then-Upgrade, `asyncio.to_thread`-Wrapping weil env.py `asyncio.run` in der uvicorn-Loop nicht laufen kann), die `main.py`-Bereinigung und der Conftest-Switch entsprechen dem Plan und wurden von mir gegen die Arbeitskopie verifiziert (u. a. Pfadauflösung `_ALEMBIC_INI` = `/app/alembic.ini` in beiden Images, Env-Präambel + `db_session` im Diff unverändert, `init_db`-Name/Signatur für `test_scheduler.py:29` erhalten, Promotion-UPDATE gegen die aufgelöste URL). Kein Critical-Finding.

### 🔴 CRITICAL (Sicherheit / Datenverlust / numerische Korrektheit)
Keine.

### 🟠 HIGH (Korrektheit / Stabilität)
1. **[Agent]** `0001.downgrade()` bricht beim ersten Aufruf — Reihenfolge-Defekt. | **Wo:** `backend/alembic/versions/0001_baseline_schema.py:217,225,236-242` | **Warum:** Der angehängte Non-ORM-Reverse-Block läuft NACH dem autogenerierten Drop-Block: (a) Zeile 225 droppt `users`, aber `user_notification_prefs` (FK → users.id) existiert noch bis Zeile 236 → `DROP TABLE users` scheitert mit "dependent objects"; (b) Zeile 217 droppt `user_favorites`, aber `op.drop_index("ix_user_favorites_user_id")` und die drei `op.drop_column(...)` (Zeilen 239-242) laufen danach auf der bereits gelöschten Tabelle → zweiter Fehler. Jedes `alembic downgrade` von head scheitert also garantiert, bevor es fertig ist — der dokumentierte Rollback-Weg der Baseline ist unbrauchbar, und kein Verification-Schritt hätte es je bemerkt (Downgrade wird nirgends ausgeführt). Der Plan (Task 2 Step 4) schrieb die Drops vor, aber nicht ihre Position im autogenerierten Block; der Coder hat sie ans Ende gehängt. | **Empfehlung:** Den gesamten Non-ORM-Reverse-Block (Zeilen 236-242) VOR die autogenerierten Drops verschieben — unmittelbar nach `op.drop_table('search_notifications')` (Zeile 216) ist die minimale Korrektur: dort ist `user_notification_prefs` vor `users` (225) und `user_favorites` samt Index/Spalten vor Zeile 217 dran. Danach einmal `upgrade head` → `downgrade 0001` → `upgrade head` auf der Scratch-DB als Smoke-Test fahren (siehe SUGGESTION 2).

### 🟡 MEDIUM (Qualität / Konventionen)
1. **[Agent]** Sentinel-Claim ist schwächer als dokumentiert: `listings.is_outdated` ist NICHT die neueste historische Spalte. | **Wo:** `backend/app/db.py:63` (Docstring „newest historical column, PLAN-024"), `db.py:74-80` (Probe) | **Warum:** `user_notification_prefs.web_push_enabled` (`db.py:282-285`-Ära, PLAN-027) und die `push_subscriptions`-Tabelle wurden später per ALTER/CREATE ergänzt. Die Probe beweist damit nur, dass die alte ALTER-Kette mindestens bis PLAN-024 gekommen ist — nicht „completed", wie der Docstring behauptet. Konkreter Stempel-Fehlerfall (die vom Orchestrator gestellte Frage 2): Eine DB, die `is_outdated` hat, aber andere 0001-Objekte fehlen (unterbrochener Boot alter Code, der nie wieder lief; partielles Schema-Restore), wird auf 0001 gestempelt, `0002` läuft „erfolgreich", die DB gilt als head — die fehlenden Spalten surface erst zur Laufzeit als Raw-SQL-Fehler (z. B. fav_sweep `last_known_price_numeric`, prefs `web_push_enabled`). Das Risiko ist real klein (die alte Kette lief bei jedem Boot und heilte sich selbst), aber der Misstempel wäre still bis zum ersten Consumer. | **Empfehlung:** Docstring präzisieren und die Probe um 1-2 der tatsächlich neuesten ALTER-Objekte erweitern (z. B. `user_notification_prefs.web_push_enabled`) — vier Zeilen, keine Architekturänderung; alternativ den verbleibenden Rest als bewusste Annahme in `limitations.md` dokumentieren (dann aber mit korrektem Claim).
2. **[Agent]** Drift-Guard hat eine blinde Stelle genau in der Fehlerklasse von Plan-Review-Zyklus-1-BLOCKING-1. | **Wo:** `backend/tests/test_db_migrations.py:19-35` (`_HAND_MANAGED_TABLES`-Exclusion) | **Warum:** `llm_models` und `user_notification_prefs` werden tabellenweise komplett aus `compare_metadata` ausgeschlossen — jede Regressions-DDL in diesen Tabellen (z. B. nochmaliges Weglassen von `is_active`, exakt der Bug, den nur der menschliche Plan-Review 2026-11-08 fing) bleibt dauerhaft grün. Die anderen ORM-Tabellen sind hart geschützt, die beiden Raw-SQL-Tabellen gar nicht. | **Empfehlung:** Kompakte strukturelle Assertions für die beiden Tabellen ergänzen (Spalten-/Index-Namen via `information_schema` bzw. `inspect()`, analog `test_analysis_db.py:37-51`) — einmalige ~20 Zeilen, die die Lücke des Tabellenfilters schließen.
3. **[Agent, mit Frage]** `TEST_DATABASE_URL`-Precedence im Boot-Pfad ist ungeschützt gegen Env-Leakage in Runtime-Container. | **Wo:** `backend/app/db.py:33-35` (`_resolved_database_url`), `backend/app/main.py:35-36` | **Warum:** `init_db()` unterwirft sich beim echten Boot bedingungslos `TEST_DATABASE_URL`. Ist die Variable versehentlich im Container-Env gesetzt (compose-Umgebung, `.env`, Release-Workflow), migriert der Produktions-Boot die falsche DB. Compose-/Workflow-Dateien liegen außerhalb meines Review-Scopes, das Briefing sagt nicht, dass die Variable pytest-/lokal-only ist — ich kann es nicht verifizieren und stelle es deshalb explizit als Frage an den Orchestrator: Ist `TEST_DATABASE_URL` garantiert nie im Runtime-Env der Container? (In-Test habe ich den Pfad trace-verifiziert: Fixture-Engine, Env-Assignment, `probe_engine` und env.py lösen alle auf dieselbe `test_db_url` auf; es gibt keinen Pfad zu `settings.DATABASE_URL`, solange Tests laufen — die Conftest-Frage 3 ist damit nein.) | **Empfehlung:** In `init_db()` beim gesetzten `TEST_DATABASE_URL` außerhalb eines pytest-Kontexts (`"PYTEST_CURRENT_TEST" not in os.environ`) einen lauten Warning-Log ausgeben; bzw. Orchestrator bestätigen lassen, dass die Variable nirgends in compose/prod-Env auftaucht.

### 🟢 LOW (Nits)
1. **[Agent]** Stamp-Bootstrap ist nicht concurrency-sicher: Zwei parallel bootende Instanzen sehen beide fehlendes `alembic_version` und stempeln/upgraden concurrently; Alembic nimmt keinen Advisory-Lock. | **Wo:** `backend/app/db.py:68-91` | **Warum:** Heute Single-Instance (compose), also theoretisch — aber der Bootstrap läuft auch bei jedem `restart backend` gegen die bereits gestempelte DB (dort unkritisch, nur `upgrade head`). | **Empfehlung:** Akzeptieren und wissen; erst bei Scale-out (pg advisory lock um den Bootstrap) behandeln.
2. **[Agent]** `DROP SCHEMA public CASCADE` im Session-Fixture hat keinen Fehlgriff-Schutz. | **Wo:** `backend/tests/conftest.py:44-46` | **Warum:** Zeigt `TEST_DATABASE_URL` versehentlich auf `rcscout` (dev), löscht der erste Testlauf das komplette Dev-Schema inkl. Daten — der alte Tabellen-Drop hatte dieselbe Klasse, aber deutlich kleineren Radius. | **Empfehlung:** Im Fixture einen billigen Guard einziehen (z. B. DB-Name muss `test` enthalten, sonst `pytest.exit`/Assert).
3. **[Agent]** `alembic.ini:90` behält den generierten Platzhalter `sqlalchemy.url = driver://user:pass@localhost/dbname`. | **Wo:** `backend/alembic.ini:90` | **Warum:** Online wird die URL von env.py immer überschrieben; nur `alembic downgrade/upgrade --sql` (Offline-Mode) würde den invaliden Platzhalter als Dialektquelle nutzen und krachend scheitern. Irreführend für künftige CLI-Nutzung ohne Kontext. | **Empfehlung:** Platzhalter auskommentieren mit Hinweis „URL kommt aus app.config / TEST_DATABASE_URL via env.py".

### 💡 SUGGESTION (optionale Verbesserungen)
1. **[Agent]** `compare_server_default=True` nur im Drift-Guard-Kontext aktivieren (`test_db_migrations.py:41-44`, nicht env.py): Die Server-Defaults sind seit der strukturell verifizierten Baseline kanonisch — ein einmaliger Triage-Lauf würde Default-Drift (Spalte mit Model-Default, Migration ohne `server_default`) ab sofort hart fangen; genau diese Drift-Klasse ist heute grün (Antwort auf Pflichtfrage 1a).
2. **[Agent]** Downgrade-Smoke-Test ergänzen, sobald HIGH-1 behoben ist: auf der Scratch-DB `upgrade head` → `downgrade base` → `upgrade head` einmalig im Verification-Fahrplan (oder als Integrationstest) — die Kette ist danach zum ersten Mal tatsächlich als Rollback-Weg erprobt.

### Test-Diff-Audit (Pflichtteil)
- **`test_db_migrations.py` (Full-Rewrite, 9145abc):** Legitim — plan-mandatiert (Task 4 Step 2; Filter-Spez aus Plan-Review-Zyklus-1-BLOCKING-4). Der Intent des alten Guards (saved_searches-PLAN-031-Drift) ist vom neuen Guard voll abgedeckter als zuvor: `saved_searches` ist nicht excluded, ein Model-Column ohne Migration erzeugt `add_column`-Diff → FAIL; zusätzlich deckt er jetzt alle 9 ORM-Tabellen statt nur der 9 Filter-Spalten einer Tabelle. Kein unjustified weakening.
- **`test_analysis_db.py` (Modification, 9145abc):** Legitim — plan-mandatiert (Task 4 Step 3: der Engine-Swap hätte unter dem Runner die falsche DB probeiert). Alle 4 Testmethoden behalten ihre Assertions unverändert (diff-verifiziert); entfernt wurden nur der Monkeypatch-Block, ein ungenutzter `pytest_asyncio`-Import und der Docstring-Ausdruck. Kein weakening.
- **`conftest.py` (Modification, 9145abc):** Legitim — Schema-Rebuild-Block exakt nach Plan Task 4 Step 1 ersetzt; Env-Präambel (Zeilen 1-11) und `db_session`-Fixture diff-verifiziert unberührt. Die zusätzlichen Ruff-Auto-Fixes (noqa-Entfernung, `datetime.now(UTC)`, Import-Sortierung) sind stilistisch, assertions-neutral und im Commit-Body dokumentiert. Kein weakening, keine deletion.

### Pflichtfrage: falsche Implementierung, die die Tests grün lässt
1. **Drift-Guard:** Eine NEUE Model-Spalte ohne Migration → FAIL (Filter ist exakt-namenbasiert, `saved_searches` nicht excluded). Grün bleiben: (a) fehlender/geänderter `server_default` in einer Migration (`compare_server_default` aus → SUGGESTION 1); (b) jede DDL-Änderung innerhalb `llm_models`/`user_notification_prefs` (Tabellen komplett excluded → MEDIUM-2; die `is_active`-Klasse von BLOCKING-1 würde heute grün durchlaufen); (c) konstruiert: neuer Index namens `ix_user_favorites_user_id` auf fremder Tabelle (Filter ist name-only, ignoriert Tabelle).
2. **Runner-Bootstrap:** Ja — siehe MEDIUM-1: Sentinel-only-Gating stempelt jede DB mit `listings.is_outdated`, auch wenn weitere 0001-Objekte fehlen (`web_push_enabled` ist tatsächlich neuer als der Sentinel; der Docstring-Claim „newest historical column" ist falsch). Der normale Fehlpfad (kein Sentinel) schlägt wie geplant laut fehl.
3. **Conftest-Switch:** Nein — trace-verifiziert migriert die Testausführung immer die DB aus `TEST_DATABASE_URL`/Default `rcscout_test`; Residual-Risiko ist nur die Runtime-Container-Frage aus MEDIUM-3.

### Gegenfrage — „What I was not asked about"
1. **Rollback-Semantik des Rollouts insgesamt:** (a) `alembic downgrade` ist unverifiziert und laut HIGH-1 gebrochen; (b) Rollback auf das ALTE Image nach dem ersten Stamp: die alte `init_db()` recreiert freudig die Legacy-Duplikat-Indizes und ALTERs, und ein erneuter Boot des neuen Codes sitzt schon auf head → `0002` läuft nie wieder → die Duplikate bleiben dauerhaft. Gewollt/akzeptiert, oder limitations-Eintrag?
2. **`TEST_DATABASE_URL`-Begrenzung auf die Test-Umgebung** (compose `.env`, Release-Workflow) — MEDIUM-3, bitte bestätigen.
3. **Prod-DB-Privilegien:** Der Boot-Migration läuft mit dem App-DB-User; Stamp+DDL brauchen CREATE/ALTER. Dev-CT-User ist Superuser; die Prod-VPS-Rolle (nächster Release bootet blind in den Stamp-Pfad) ist im Scope-out — wurde sie gegen DDL-Rechte geprüft?
4. **Direkte `app.db.engine`-Consumer:** Der Conftest-Patch leitet nur `AsyncSessionLocal` und die Dep-Overrides um — Produktion	code, der `engine` direkt importiert, würde in Tests gegen die Dev-DB laufen. Vor diesem Zyklus genauso (keine Regression), aber die alten Engine-Monkeypatch-Netze (`test_db_migrations.py:24`, `test_analysis_db.py:44-49`) sind jetzt weg; ich durfte app/-Dateien außerhalb des Scopes nicht lesen: Bitte bestätigen, dass `grep -rn "from app.db import engine\|app\.db\.engine" backend/app/` leer ist.
5. **Boot-Zeit-DLL im Lifespan:** Erster Boot auf großen DBs macht Stamp+Upgrade synchron im Startup — Blocking der Health-Route bis zur fertigen Migration; `deploy.sh`-Health-Timeout ist darauf nicht explizit ausgelegt. Bei 8k Listings unkritisch, aber beim ersten Prod-Boot wissen.

## Code Review — python, cycle 2
<!-- dglabs-agent-review-python — 2026-11-08 -->

**Files Reviewed:** backend/alembic/versions/0001_baseline_schema.py (cff7bc3, 9dfc16d), backend/alembic.ini (cff7bc3), backend/app/db.py (7e4bb80), backend/tests/test_db_migrations.py (1a31828), backend/tests/conftest.py (1a31828), docs/PLAN_039_alembic_migrations.md (384ad95) — Diffs geprüft per `git show`; zusätzlich Vorläufer-`db.py` aus der Git-Historie (022645a~1) zur Verifikation der Sentinel-Chain-Reihenfolge.
**AI-Review (zai-review):** Fix-Cycle-Verifikation als Diff-Audit gegen die eigenen Cycle-1-Findings; kein zweiter Provider-Lauf angesetzt (fünf kleine, exakt gemappte Fix-Diffs; Proxy/Gemini standen in Zyklus 1 ohnehin nicht zur Verfügung).
**Verdict:** MINOR

### Fix-Verifikation (Cycle-1-Blocker)
1. **HIGH-1 — RESOLVED (cff7bc3).** Der Non-ORM-Reverse-Block steht jetzt direkt nach `op.drop_table('search_notifications')` und VOR den autogenerierten Drops: `user_notification_prefs` vor `users` (FK-Ordnung ✓), `ix_user_favorites_user_id` + `last_known_*` vor `drop_table('user_favorites')` ✓. Komplette Downgrade-Sequenz von head einmal manuell durchverifiziert — keine weitere FK-/Existenz-Verletzung in der Reihenfolge; durch den CT-Smoke-Test (upgrade → downgrade base → upgrade, 3/3) zusätzlich empirisch belegt.
2. **MEDIUM-1 — RESOLVED mit Rest (LOW-1).** Dual-Sentinel (`COUNT(*) == 2` über `is_outdated` + `web_push_enabled`) korrekt implementiert und strikt stärker; Docstring und Probe sind intern konsistent („prove the chain ran to completion through PLAN-027"). Rest siehe LOW-1: das Superlativ-Wort „newest object of the raw-SQL chain" ist (wieder) falsch.
3. **MEDIUM-2 — RESOLVED mit Rest (LOW-2).** `test_raw_sql_tables_have_exact_columns` assertet exakte Spaltensets beider Raw-SQL-Tabellen (inkl. `is_active`, `web_push_enabled`) mit fehlhlerdifferenzierter Message (missing/unexpected) — gute Assertion-Qualität. Rest siehe LOW-2: Namen-only, keine Typen/Indizes/FKs.
4. **MEDIUM-3 — RESOLVED.** Warning bei `TEST_DATABASE_URL` außerhalb pytest; die Begründung für `sys.modules` statt `PYTEST_CURRENT_TEST` (letzteres ist während Session-Fixtures unset — genau der Pfad, über den conftest `init_db()` aufruft) ist korrekt. Plus Orchestrator-Nachweis: Variable in keinem compose/env/workflow. Laufzeit-Guard + Env-Grep zusammen ausreichend (Log-Hygiene-Nit: LOW-3).
5. **LOW-2 — RESOLVED.** Misfire-Guard parst den DB-Namen korrekt (`rsplit`/`split("?")`, Query-Parameter abgetrennt), failt closed, bricht mit `pytest.exit(returncode=1)` die ganze Session ab — richtig für eine Schema-löschende Session-Fixture.
6. **LOW-3 — RESOLVED.** Platzhalter auskommentiert mit Hinweis auf die Runtime-Auflösung via env.py. (Offline-Mode `--sql` war vorher schon nicht nutzbar; kein funktionaler Verlust.)
7. **Neu, 9dfc16d — korrekt.** Der Smoke-Test fing den echten Sekundärdefekt: `0002.downgrade` benennt `ix_login_events_logged_in_at` zurück, worauf `0001.downgrade`'s strikter Drop scheitert. `DROP INDEX IF EXISTS` toleriert beide Namen. Ich habe gegen `0002.downgrade` geprüft, dass kein weiterer Index in `0001.downgrade` betroffen ist: `ix_login_events_user_id` wird von 0002.downgrade nur zusätzlich recreiert, nie umbenannt ✓; die recreierten Legacy-Duplikate verschwinden mit ihren Tabellen ✓.

### Test-Diff-Audit
- **`test_db_migrations.py` (1a31828):** Reiner Addition (+56 Zeilen: Konstante + Test), keine bestehende Assertion berührt. Plan-Mandat = Cycle-1-MEDIUM-2 ✓ legitim.
- **`conftest.py` (1a31828):** Reiner Addition (+9 Zeilen Guard vor dem DROP-Block, korrekt platziert); Env-Präambel und Fixtures unberührt. Plan-Mandat = Cycle-1-LOW-2 ✓ legitim.
- **Kein weakening, keine Deletion.** Testkonsistenz: 6 passed (5 + 1 neuer Test) deckt sich mit dem Commit.

### Pflichtfrage: falsche Implementierung, die `test_raw_sql_tables_have_exact_columns` grün lässt
Ja, drei konkrete: (a) eine Migration oder Hand-DDL-Regression, die eine Raw-SQL-Spalte mit RICHTIGEM Namen aber FALSCHEM Typ recreiert (z. B. `web_push_enabled VARCHAR(5) DEFAULT 'true'` statt BOOLEAN) — namensgleich, Test grün, und `compare_metadata` kann es auch nicht fangen (Tabellen-Exclusion); (b) Wegfallen von `ix_llm_models_position` aus `0001` — Index-Namen werden nicht geassertet (in Cycle-1-MEDIUM-2 ausdrücklich Teil der Empfehlung); (c) Weglassen des FKs `user_notification_prefs.user_id → users ON DELETE CASCADE` — grün, würde Prefs-Zeilen beim DSGVO-Hard-Delete orphanen. Typen/Indizes/FKs dieser beiden Tabellen wurden bisher nur einmalig beim Build-Zeit-Struktur-Diff geprüft, nie stehend — siehe LOW-2.

### 🟡 MEDIUM
Keine.

### 🟢 LOW (Nits)
1. **[Agent]** Sentinel-Superlativ erneut falsch + residuales Misstempel-Fenster. | **Wo:** `backend/app/db.py:65` („the newest object of the raw-SQL chain"), `docs/PLAN_039_alembic_migrations.md:17` („PLAN-027, newest raw-SQL-chain object") | **Warum:** Verifiziert gegen den Vorläufer-`db.py` (Git-Historie 022645a~1): Auf PLAN-027 (`web_push_enabled`, dort ca. Zeile 285) folgen im alten Chain PLAN-033 — `CREATE TABLE login_events` + `idx_login_events_*` (ca. Zeilen 294-306) sowie der saved_searches-FK-Rebuild als letzte Anweisung. Das Superlativ-Claim ist also (wieder) falsch — dieselbe Fehlerklasse wie Cycle-1-MEDIUM-1, nur eine Stufe später: Eine DB mit beiden Sentinels, aber ohne `login_events` (Unterbrechung im Fenster PLAN-027→PLAN-033, danach nie wieder mit altem Code gebootet) wird weiterhin auf 0001 gestempelt, ohne dass 0001 die Tabelle erzeugt → `UndefinedTable` beim ersten OAuth-Login statt laut beim Boot. Fenster realistisch minimal (Selbstheilung durch alte Boots), aber Claim und Realität sind wieder nicht deckungsgleich — und der Prod-Risiko-Satz im Plan („routes such a DB to the upgrade path") gilt für dieses Fenster ebenfalls nicht. | **Empfehlung:** Entweder `to_regclass('login_events')` als dritte Probe ergänzen (eine Zeile, schließt das Fenster komplett — login_events ist das letzte CREATE des Chains), oder das Wording in db.py + Plan auf „newest non-ORM object" korrigieren (dann stimmt es: alle PLAN-033-Objekte sind ORM-abgedeckt) und die Grenze in der limitations-Notiz dokumentieren.
2. **[Agent]** Raw-SQL-Tabellen-Test deckt nur Spaltennamen ab. | **Wo:** `backend/tests/test_db_migrations.py:28-52,79-105` | **Warum:** Siehe Pflichtfrage — Typen, `ix_llm_models_position` und der prefs-FK sind stehend ungeschützt; alle drei sind heute korrekt (Build-Zeit-Struktur-Diff), es fehlt nur die Regression-Vorsorge. | **Empfehlung:** Test um `{str(col["type"]) for col in insp.get_columns(table)}`, `{idx["name"] for idx in insp.get_indexes(table)}` und eine FK-Assertion erweitern (Inspector liefert alle drei, ~10 Zeilen).
3. **[Agent]** MEDIUM-3-Warning loggt die vollständige URL inkl. Credentials. | **Wo:** `backend/app/db.py:70-74` | **Warum:** `_resolved_database_url()` enthält `user:password@host` (dev: `rcscout:rcscout_dev@...`) und landet im Log des Misconfig-Falls. Hobby-Grade-Creds, aber Logs geraten in Sammler — und der Guard soll gerade in Fremd-Umgebungen warnen. | **Empfehlung:** `sqlalchemy.engine.url.make_url(url).render_as_string(hide_password=True)` loggen oder nur den DB-Namen.

### 💡 SUGGESTION (optionale Verbesserungen)
1. **[Agent]** Downgrade-Smoke-Test automatisieren: Er ist aktuell ein manueller CT-Schritt im Plan-Verification (384ad95) — künftige Migrationen mit gebrochenem Downgrade laufen wieder unbemerkt durch Tests/CI. Ein Integrationstest (Test-DB: `downgrade base` → `upgrade head`; das conftest-Fixture baut das Schema ohnehin frisch) kostet ~10 Zeilen und macht die Garantie dauerhaft.

### Gegenfrage — „What I was not asked about" (Cycle 2)
1. **Kein stehender Downgrade-Schutz:** siehe SUGGESTION 1 — der Smoke-Test ist ein manueller Release-Schritt, kein Test; nichts automatisiert bewacht die Downgrade-Pfade künftiger Migrationen.
2. **`downgrade base` auf gestempelten DBs löscht Daten:** `0001.downgrade` droppt alle Tabellen als echtes DDL — auch auf Dev/Prod-DBs, die nur gestempelt wurden (Stamp ≠ applied 0001). Alembic-Natur, aber niemand hat gefragt, ob dieser Operator-Weg dokumentiert ist; ein Satz in der limitations-Notiz („downgrade base = Datenverlust, nie gegen rcscout ausführen") wäre Vorsorge.
3. **Positive Feststellung statt Frage:** Die Sentinel-Beschreibung existiert an zwei Stellen (db.py-Docstring, Plan Breaking-Changes #4) — 384ad95 hat beide konsistent geändert, Drift-frei; sie sind damit aber manuell synchron zu halten (die LOW-1-Wording-Korrektur muss beide Stellen gleichzeitig treffen).
