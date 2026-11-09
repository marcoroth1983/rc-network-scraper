# PLAN_039 — Alembic Migrations Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use dglabs-executing-plans to implement this plan task-by-task.

**Review log:** [`REVIEW_039_alembic_migrations.md`](REVIEW_039_alembic_migrations.md)

**Goal:** Replace the ad-hoc `init_db()` ALTER TABLE pile (run on every backend boot) with a proper Alembic migration chain; schema changes reach dev/prod DBs as versioned, reviewable SQL.

**Architecture:** Alembic (async template) lives in `backend/alembic/`, URL resolved from app settings (`TEST_DATABASE_URL` override for tests — honored identically by `env.py` and the `init_db()` runner). A single baseline migration `0001` captures today's full schema (ORM tables via autogenerate + the 4 raw-SQL objects hand-added), `0002` removes the two redundant legacy duplicate indexes and renames the one legacy index without a canonical counterpart. `app/db.py:init_db()` becomes a thin runner: pre-Alembic databases are stamped at **`0001`** (not head) and then upgraded, so `0002`'s index cleanup actually executes and every environment converges on canonical index names; fresh databases run `upgrade head` directly. Owner promotion preserved. `main.py:lifespan` keeps calling `init_db()` — deploy.sh and all compose files stay untouched.

**Tech Stack:** Alembic ≥1.14 (async env), SQLAlchemy 2 async, PostgreSQL 16, FastAPI lifespan.

**Breaking Changes:** Yes —
1. `init_db()` no longer tolerates drift by patching columns at boot; a failed migration now aborts backend startup (loud instead of silent). Recovery: fix migration, restart.
2. The PLAN-021 boot-time `model_type`/`model_subtype` normalization block in `main.py` is deleted (its own comment says "remove in next release"). Rows were normalized by months of boot runs; the PLAN-038 strict LLM schema writes normalized values. Residual dirty values are not re-clamped — accepted risk, flagged in `limitations.md` (Task 5).
3. Backend image gains the `alembic` dependency (rebuild required).
4. Pre-Alembic databases (local dev, homelab dev CT, prod VPS) are stamped at `0001` and then upgraded on first boot with the new code — `0002` runs as real DDL against them (drops the legacy duplicates, renames the logged_in_at index); schema state is otherwise untouched. Assumption: every existing DB has run the old `init_db()` to completion (it ran on every boot, everywhere). Guard: sentinel triple `listings.is_outdated` (PLAN-024), `user_notification_prefs.web_push_enabled` (PLAN-027) and `login_events.user_id` (PLAN-033 — the last object the historical chain created) must all exist, else the upgrade path runs and fails loudly on the existing tables. Prod needs **no manual step**; it picks this up on the next release.

---

## Context (verified in-repo, 2026-11-08)

**Current state — `backend/app/db.py:18-334` (`init_db()`):** ~330 lines of idempotent DDL + data backfills executed in one transaction on every startup, called from `main.py:37-38` (`lifespan`). Contains: `create_all`, ~40 `ALTER TABLE ... ADD/DROP COLUMN`, 4 `CREATE TABLE IF NOT EXISTS` (3 of them non-ORM), historical data backfills (favorites migration, created_at backfill, is_outdated backfill, saved_searches FK cascade rebuild, admin role promotion).

**Callers of `init_db` (grep-verified — name must stay `init_db`):**
- `backend/app/main.py:37-38` — lifespan
- `backend/tests/test_db_migrations.py:32` — rewritten in Task 4
- `backend/tests/test_analysis_db.py:40-52` — rewritten in Task 4 (monkeypatches `db_module.engine` — breaks under Alembic, must go)
- `backend/tests/test_scheduler.py:29` — patches `app.db.init_db` (no change needed if name/signature kept)

**Non-ORM database objects** (exist in DB, created only by raw SQL in `init_db()`, NOT in `models.py` — baseline must add them by hand):
1. Table `llm_models` **incl. `is_active`** + index `ix_llm_models_position` (DDL source `db.py:164-183`; consumers: `app/analysis/model_cascade.py:71` — `WHERE is_active = TRUE` on every cascade load — and `app/api/admin.py:103,120,122`, all raw SQL)
2. Table `user_notification_prefs` + `web_push_enabled` column (DDL source `db.py:184-194` + `db.py:282-285`; consumer: `app/notifications/prefs.py` — raw SQL)
3. Columns `user_favorites.last_known_is_sold`, `last_known_price_numeric`, `last_known_scraped_at` (DDL source `db.py:195-206`; consumer: `app/notifications/fav_sweep.py` raw SQL; also hand-added in `tests/conftest.py` because they are not in the ORM)
4. Index `ix_user_favorites_user_id` (DDL source `db.py:138-140`) — raw-SQL-created index on the ORM table `user_favorites` (the ORM models only the composite PK; `user_id` has no `index=True`). Mirrored in the baseline and excluded from the drift guard.

**ORM tables (9, `models.py` — grep `__tablename__`):** `listings`, `plz_geodata`, `intl_geodata`, `users`, `login_events`, `saved_searches`, `search_notifications`, `user_favorites`, `push_subscriptions`.

**Known index-name drift between DB reality and ORM autogenerate** — corrected 2026-11-08 (verified live on the dev CT via `docs/scratch/dev_idx.txt` vs `fresh_idx.txt`; the original analysis below this note wrongly assumed the canonical names were absent from existing DBs): the old `init_db()` ran `Base.metadata.create_all` on every boot, so every existing DB carries the ORM-canonical indexes (from the models' pre-existing `index=True`) **and** the raw-SQL legacy duplicates beside them:

| Index on existing DBs today (both names coexist unless noted) | Origin |
|---|---|
| `ix_push_subscriptions_user_id` + duplicate `ix_push_subscriptions_user` (`db.py:278-281`) | create_all (ORM `index=True`) + raw SQL duplicate |
| `ix_login_events_user_id` + duplicate `idx_login_events_user_id` (`db.py:305-308`) | create_all (ORM `index=True`) + raw SQL duplicate |
| `idx_login_events_logged_in_at` only (`db.py:299-302`) — **no** canonical counterpart (`logged_in_at` had no `index=True` pre-PLAN-039) | raw SQL only |
| `ix_user_favorites_user_id` (`db.py:138-140`) — raw-SQL index on the ORM table; composite PK does not cover it by name; no ORM counterpart | raw SQL only |

Policy: canonical names win. Migration `0002` **drops** the two redundant legacy duplicates (`DROP INDEX IF EXISTS` — identical btree definitions on the same columns, zero capability loss) and **renames** `idx_login_events_logged_in_at` to `ix_login_events_logged_in_at` (safe: target did not exist on existing DBs; `models.py` gains `index=True` on `logged_in_at` in this plan). A pure rename of the first two would abort with `relation ... already exists` during the stamp-then-upgrade bootstrap. `0002` is a no-op on fresh databases (0001 already created the canonical names). The bootstrap stamps pre-Alembic DBs at `0001` and then upgrades, so `0002` really runs there. `ix_user_favorites_user_id` is kept as-is (DB truth) — mirrored into the baseline and excluded from the drift guard.

**Test DB:** tests run inside the dev container against `rcscout_test` (`TEST_DATABASE_URL`, default `postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_test`, `conftest.py:25-28`). Command per `CLAUDE.md`: `docker compose exec backend pytest tests/ -v`. Test DB was created manually once (limitation doc); it already exists.

**Deployment topology:**
- Local dev: `docker-compose.yml` (db 5433, backend 8002, bind mount `./backend:/app`)
- Dev on **homelab** (`deploy.sh`, PLAN_010): `ssh deploy@192.168.2.183`, CT dir `/opt/rcn-scraper`, `docker compose -f docker-compose.yml -f docker-compose.ct.yml --env-file .env up -d --build --remove-orphans`, health at `http://192.168.2.183:4200/`. **This plan changes nothing in deploy.sh / compose files** — the CT is deployed via the existing script (existing schema, as the Human requested).
- Prod VPS (`152.53.238.3`): release workflow + `docker-compose.prod.yml`; **out of scope here**, auto-stamps on next release boot.
- `Dockerfile.prod` does `COPY . .` → `alembic/` + `alembic.ini` ship in the prod image automatically. Dev image bind-mounts `./backend` → same files visible.

**Not in scope:** fresh-install seeding (plz/intl geodata via `seed_plz`/`seed_intl` stays manual), admin-role design (backlog candidate: env-based `ADMIN_EMAILS` promotion at OAuth upsert), prod release, frontend.

**Backlog ticket:** quoted verbatim by the Human ("rcn-scraper ohne Migrationstool — Schema-Änderung via ALTER TABLE ... ADD COLUMN IF NOT EXISTS im Lifespan — der schlimmste Ausreißer — Backlog-Ticket: auf Alembic umstellen (FastAPI-Standard)"). The text is **not** located anywhere in `docs/` (grep for Alembic/Migrationstool/Ausreißer: only archive plans) — it comes from an external tracking note. Closure: CHANGELOG entry (Task 5) + Human's external note.

---

## Pre-Write Scan Results (mandatory, enumerated)

- `grep init_db` → callers listed above; name/signature preserved by design.
- `grep llm_models` raw-SQL consumers → `model_cascade.py`, `admin.py`, `db.py` (`extractor.py` mentions `llm_models` in a docstring only) — baseline DDL must match `db.py:164-183` verbatim.
- `grep user_notification_prefs` → `prefs.py`, `db.py` — baseline must match `db.py:184-194` + `db.py:282-285` verbatim.
- `grep price_indicator|is_favorite` in `app/` → only Pydantic response fields in `routes.py` (no DB dependency) — historical DROP statements are dead code, safe to delete.
- `grep marco.roth1983` in `app/` → `config.py:94` (VAPID subject), `db.py:81` (role promotion), `db.py:152` (legacy favorites backfill). Promotion stays; legacy backfill dies with the pile.
- Package scripts verified: test command `docker compose exec backend pytest tests/ -v` from `CLAUDE.md`; no package.json/npm scripts touched.

---

## Execution Environment (deviation, 2026-11-08)

**All `docker compose`, `psql`, `alembic`, and `pytest` commands in Tasks 1–4 and Verification run on the homelab dev CT** (host `webdev`, `192.168.2.183`, project dir `/opt/rcn-scraper`) — not on the local Windows machine, whose Docker Desktop/WSL2 is broken (BIOS virtualization disabled after a RAM swap / CMOS reset). Command-host deviation only; no scope change. Verified 2026-11-08: CT reachable, rcn stack running, `rcscout` superuser, `listings` = 8018 rows, sentinel `is_outdated` present, `rcscout_test` created.

- **SSH prefix for one-off commands:**
  ```bash
  ssh -o BatchMode=yes deploy@192.168.2.183 \
    "cd /opt/rcn-scraper && docker compose -f docker-compose.yml -f docker-compose.ct.yml --env-file .env exec -T db psql -U rcscout -d rcscout -Atc '<sql>'"
  ```
  For one-off containers use `run --rm --no-deps backend <cmd>` instead of `exec backend ...` (keeps WIP code off the live services).
- **File sync local → CT** (same excludes as `deploy.sh`, but WITHOUT the compose-up step — the running dev stack is not touched during Tasks 1–2):
  ```bash
  tar czf - --exclude=.git --exclude=node_modules --exclude=dist --exclude=.next --exclude=coverage . \
    | ssh -o BatchMode=yes deploy@192.168.2.183 "tar xzf - -C /opt/rcn-scraper"
  ```
- **File sync CT → local** (generated files only — alembic scaffold, `0001`):
  ```bash
  ssh -o BatchMode=yes deploy@192.168.2.183 "cd /opt/rcn-scraper && tar czf - backend/alembic backend/alembic.ini" | tar xzf -
  ```
  Every remote command batch must be preceded by an up-sync; generated files are pulled back and committed locally, so the next up-sync is a no-op for them.
- The Task 2 Step 6 reference DB ("real dev DB") is the CT's `rcscout`; the scratch DB `rcscout_fresh` is created there too.
- The CT hosts other projects' containers (immo-calculator, d2x-control-plane, mfc-bussard, todolist, vibe-trading) — only project-scoped compose commands inside `/opt/rcn-scraper`; no global docker operations; no `deploy.sh` during Tasks 1–2 (it would bounce the live stack).

---

### Task 1: Alembic scaffolding (async env, settings-driven URL) [DONE]

**Files:**
- Modify: `backend/requirements.txt`
- Create (generated, then edited): `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`, `backend/alembic/versions/` (empty)

**Step 1: Add dependency**

`backend/requirements.txt` — append one line after `sqlalchemy[asyncio]>=2.0`:

```
alembic>=1.14
```

**Step 2: Rebuild the dev image** (package-manager op — approved via this plan; pip runs inside `docker build` only)

```bash
docker compose build backend
```

**Step 3: Generate the scaffold inside the container** (bind mount writes straight into the repo)

```bash
docker compose exec backend alembic init -t async alembic
```

This creates `backend/alembic/` and `backend/alembic.ini`. Keep both as generated.

**Step 4: Edit `backend/alembic.ini`** — only two changes, keep the generated logging config:
- `script_location = %(here)s/alembic` (anchored to the ini location, not the process CWD — makes `Config(str(_ALEMBIC_INI))` robust regardless of WORKDIR)
- `file_template = %%(rev)s_%%(slug)s`
- Confirm `prepend_sys_path = .` is present (default from `alembic init`).

**Step 5: Replace `backend/alembic/env.py` entirely with:**

```python
"""Alembic environment — async engine, URL from app settings.

TEST_DATABASE_URL (set by the pytest harness) redirects all migrations to the
throwaway test database; otherwise app settings.DATABASE_URL is used.
"""
import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# prepend_sys_path = . in alembic.ini makes `app` importable from /app (container CWD).
from app.models import Base  # noqa: E402

target_metadata = Base.metadata

if os.environ.get("TEST_DATABASE_URL"):
    config.set_main_option("sqlalchemy.url", os.environ["TEST_DATABASE_URL"])
else:
    from app.config import settings  # noqa: E402

    config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

Note: `compare_server_default` is deliberately **not** set — server_default string nuances (`'false'` vs `false`, `now()`) produce false-positive diffs. Type comparison is on. If the Task 4 drift test later proves silent default-drift matters, revisit.

**Step 6: Commit**

```bash
git add backend/requirements.txt backend/alembic.ini backend/alembic/
git commit -m "feat(backend): add alembic scaffolding (async env, settings-driven URL)"
```

---

### Task 2: Baseline migration `0001` + index alignment `0002` [DONE]

> **Resolution note 2026-11-08:** the originally planned `0002` (pure renames) was found defective during
> the Step 6 reconciliation — the dev DB already carries the canonical `create_all` index names alongside
> the legacy duplicates, so renames would abort with `relation ... already exists`. Corrected to
> DROP-legacy-duplicates + rename `idx_login_events_logged_in_at` (details in the corrected Context table
> and Step 5 block above). Re-verified: cols/con diffs empty; idx diff = exactly the 3 dev-only legacy
> extras. Scratch DB dropped; scratch diff files removed.

**Depends on:** Task 1

**Files:**
- Create: `backend/alembic/versions/0001_baseline_schema.py` (autogenerated, then hand-patched)
- Create: `backend/alembic/versions/0002_align_legacy_index_names.py`
- Modify: `backend/app/models.py:104` (`logged_in_at` gets `index=True`)

**Step 1: Declare `logged_in_at` index in the ORM** — `backend/app/models.py:104`, mirror the FK-column style above it:

```python
    logged_in_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
```

**Step 2: Create an empty scratch database** (local dev: `rcscout` is the cluster superuser created by `POSTGRES_USER`)

```bash
docker compose exec db psql -U rcscout -c "DROP DATABASE IF EXISTS rcscout_fresh; CREATE DATABASE rcscout_fresh;"
```

**Step 3: Autogenerate the baseline against the empty DB** (reuse the `TEST_DATABASE_URL` override — env.py picks it up):

```bash
docker compose exec -e TEST_DATABASE_URL=postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_fresh backend alembic revision --autogenerate -m "baseline schema" --rev-id 0001
```

**Step 4: Hand-patch `0001_baseline_schema.py`** — append the non-ORM objects to `upgrade()` (DDL mirrors `db.py:195-206`, `db.py:164-183` incl. `is_active`, `db.py:184-194` + `db.py:282-285`, `db.py:138-140` verbatim — DB is truth):

```python
    # --- Non-ORM objects (raw-SQL managed, no SQLAlchemy model) ---

    # user_favorites snapshot columns (fav_sweep.py, raw SQL; not in the ORM)
    op.add_column("user_favorites", sa.Column("last_known_is_sold", sa.Boolean(), nullable=True))
    op.add_column("user_favorites", sa.Column(
        "last_known_price_numeric", sa.Numeric(10, 2), nullable=True))
    op.add_column("user_favorites", sa.Column(
        "last_known_scraped_at", sa.DateTime(timezone=True), nullable=True))
    # Raw-SQL index on the ORM table (composite PK does not cover it by name)
    op.create_index("ix_user_favorites_user_id", "user_favorites", ["user_id"])

    # LLM free-tier cascade (model_cascade.py, raw SQL)
    op.create_table(
        "llm_models",
        sa.Column("model_id", sa.Text(), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("context_length", sa.Integer(), nullable=True),
        sa.Column("created_upstream", sa.DateTime(timezone=True), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("last_refresh_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False,
                  server_default=sa.text("0")),
        sa.Column("disabled_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_llm_models_position", "llm_models", ["position"])

    # Per-user notification prefs (prefs.py, raw SQL)
    op.create_table(
        "user_notification_prefs",
        sa.Column("user_id", sa.Integer(), primary_key=True),
        sa.Column("new_search_results", sa.Boolean(), nullable=False,
                  server_default=sa.text("true")),
        sa.Column("fav_sold", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("fav_price", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("fav_deleted", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("web_push_enabled", sa.Boolean(), nullable=False,
                  server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
```

In `downgrade()`: drop `user_notification_prefs`, `llm_models` (+ `ix_llm_models_position`), `ix_user_favorites_user_id`, and the three `last_known_*` columns, mirroring the above.

**Step 5: Create migration `0002`**

```bash
docker compose exec backend alembic revision -m "align legacy index names" --rev-id 0002
```

Content (after the auto header; `down_revision = "0001"`):

```python
def upgrade() -> None:
    # Pre-Alembic databases carry BOTH the canonical create_all indexes (ORM
    # index=True names, created on every boot by the old init_db's create_all)
    # AND the raw-SQL duplicates on the same columns (verified 2026-11-08 on the
    # dev CT: ix_push_subscriptions_user_id + ix_push_subscriptions_user BOTH exist,
    # same for ix_login_events_user_id / idx_login_events_user_id).
    # 0002 therefore: drop the redundant legacy duplicates (identical btree
    # definitions — zero capability loss, one less write overhead) and rename the
    # single legacy index that has no canonical counterpart (logged_in_at had no
    # index=True pre-PLAN-039). No-op on fresh databases.
    op.execute("DROP INDEX IF EXISTS ix_push_subscriptions_user")
    op.execute("DROP INDEX IF EXISTS idx_login_events_user_id")
    op.execute("ALTER INDEX IF EXISTS idx_login_events_logged_in_at "
               "RENAME TO ix_login_events_logged_in_at")


def downgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user "
               "ON push_subscriptions (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_login_events_user_id "
               "ON login_events (user_id)")
    op.execute("ALTER INDEX IF EXISTS ix_login_events_logged_in_at "
               "RENAME TO idx_login_events_logged_in_at")
```

**Step 6: Reconciliation loop — upgrade scratch DB and structurally diff against real dev DB**

Plain `pg_dump` text diff is unusable here (the historical ALTER chain appended columns in a different order than model definition — pure order noise). Compare structure instead: sorted column/index/constraint tuples, order-insensitive:

```bash
docker compose exec -e TEST_DATABASE_URL=postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_fresh backend alembic upgrade head

_COLS="SELECT table_name||'|'||column_name||'|'||data_type||'|'||coalesce(character_maximum_length::text,'')||'|'||coalesce(numeric_precision::text,'')||'|'||coalesce(numeric_scale::text,'')||'|'||is_nullable||'|'||coalesce(column_default,'') FROM information_schema.columns WHERE table_schema='public' AND table_name != 'alembic_version' ORDER BY 1,2"
_IDX="SELECT tablename||'|'||indexname||'|'||indexdef FROM pg_indexes WHERE schemaname='public' AND tablename != 'alembic_version' ORDER BY 1,2"
_CON="SELECT conrelid::regclass::text||'|'||conname||'|'||pg_get_constraintdef(oid) FROM pg_constraint WHERE connamespace='public'::regnamespace AND conrelid::regclass::text != 'alembic_version' ORDER BY 1,2"
for q in "cols:$_COLS" "idx:$_IDX" "con:$_CON"; do
  name="${q%%:*}"; sql="${q#*:}"
  docker compose exec db psql -U rcscout -d rcscout -Atc "$sql" > "docs/scratch/dev_$name.txt"
  docker compose exec db psql -U rcscout -d rcscout_fresh -Atc "$sql" > "docs/scratch/fresh_$name.txt"
done
diff docs/scratch/dev_cols.txt docs/scratch/fresh_cols.txt
diff docs/scratch/dev_idx.txt docs/scratch/fresh_idx.txt
diff docs/scratch/dev_con.txt docs/scratch/fresh_con.txt
```

**Acceptance — the only remaining diffs are, enumerated:**
- `idx` diff: exactly the 3 legacy index names (dev: `ix_push_subscriptions_user`, `idx_login_events_user_id`, `idx_login_events_logged_in_at`; fresh: their canonical counterparts) — converged later by `0002` during the dev/CT deploy.
- `cols` and `con` diffs: **empty** (the `_COLS` tuple includes `character_maximum_length`/`numeric_precision`/`numeric_scale`, so VARCHAR lengths and NUMERIC scales compare too).
Anything else must be reconciled by aligning the migration (or, where the ORM is wrong, the model) to DB reality — never by loosening the baseline. Repeat Step 6 until only the enumerated diffs remain.

**Step 7: Cleanup + commit**

```bash
docker compose exec db psql -U rcscout -c "DROP DATABASE IF EXISTS rcscout_fresh;"
rm -f docs/scratch/dev_cols.txt docs/scratch/dev_idx.txt docs/scratch/dev_con.txt \
      docs/scratch/fresh_cols.txt docs/scratch/fresh_idx.txt docs/scratch/fresh_con.txt
git add backend/alembic/versions/ backend/app/models.py
git commit -m "feat(backend): baseline schema migration 0001 + legacy index alignment 0002"
```

---

### Task 3: Replace `init_db()` with the Alembic runner; delete PLAN-021 block [DONE]

**Depends on:** Task 2

**Files:**
- Rewrite: `backend/app/db.py`
- Modify: `backend/app/main.py:26,29,108-182`

**Step 1: Rewrite `backend/app/db.py`** (full new content — `engine`, `AsyncSessionLocal`, `get_session` keep their exact shape; only `init_db` changes):

```python
"""SQLAlchemy async engine, session factory, and Alembic migration runner."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(settings.DATABASE_URL, echo=False)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

_ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def _alembic_config() -> Config:
    return Config(str(_ALEMBIC_INI))


def _resolved_database_url() -> str:
    """Same precedence as alembic/env.py — tests redirect everything to the test DB."""
    return os.environ.get("TEST_DATABASE_URL") or settings.DATABASE_URL


def _upgrade_head() -> None:
    """Blocking alembic upgrade — runs in a worker thread (no running event loop)."""
    command.upgrade(_alembic_config(), "head")


def _stamp_then_upgrade() -> None:
    """Mark a pre-Alembic database as 0001, then run the rest of the chain.

    Stamping at 0001 (not head) matters: 0002 runs for real afterwards and
    converges the legacy init_db index names on existing environments.
    """
    command.stamp(_alembic_config(), "0001")
    command.upgrade(_alembic_config(), "head")


async def init_db() -> None:
    """Bring the database schema to the current Alembic head.

    All probes and the owner promotion run against the resolved URL — not the
    module engine — so the pytest harness can redirect the whole runner to the
    test database via TEST_DATABASE_URL, exactly like alembic/env.py does.

    Bootstrap for pre-Alembic databases (local dev, homelab dev CT, prod VPS):
    those were fully migrated by the historical init_db() ALTER chain on every
    boot, so the first boot on this code stamps them at 0001 and upgrades.
    The sentinel check requires listings.is_outdated (PLAN-024),
    user_notification_prefs.web_push_enabled (PLAN-027) AND login_events.user_id
    (PLAN-033 — the last object the historical chain created); together they
    prove the chain ran to its final revision. A database without all three
    takes the normal upgrade path, which fails loudly on existing tables
    rather than mis-stamping.
    """
    if os.environ.get("TEST_DATABASE_URL") and "pytest" not in sys.modules:
        from sqlalchemy.engine import make_url

        logger.warning(
            "TEST_DATABASE_URL set outside pytest — migrations will target %s",
            make_url(_resolved_database_url()).render_as_string(hide_password=True),
        )
    probe_engine = create_async_engine(_resolved_database_url())
    try:
        async with probe_engine.connect() as conn:
            has_version_table = bool((
                await conn.execute(text("SELECT to_regclass('alembic_version') IS NOT NULL"))
            ).scalar_one())
            if not has_version_table:
                sentinel_count = (
                    await conn.execute(text(
                        "SELECT COUNT(*) FROM information_schema.columns "
                        "WHERE (table_name = 'listings' AND column_name = 'is_outdated') "
                        "OR (table_name = 'user_notification_prefs' "
                        "AND column_name = 'web_push_enabled') "
                        "OR (table_name = 'login_events' AND column_name = 'user_id')"
                    ))
                ).scalar_one()
                sentinel = sentinel_count == 3

        if has_version_table:
            await asyncio.to_thread(_upgrade_head)
        elif sentinel:
            logger.info(
                "Pre-Alembic database detected — stamping 0001 + upgrade (schema current)"
            )
            await asyncio.to_thread(_stamp_then_upgrade)
        else:
            logger.info("Fresh database — running alembic upgrade head")
            await asyncio.to_thread(_upgrade_head)

        # Boot-time owner promotion — cannot live in the migration chain: the user
        # row is created by the first OAuth login, after any migration has run.
        # No-op afterwards.
        async with probe_engine.begin() as conn:
            await conn.execute(text(
                "UPDATE users SET role = 'admin' "
                "WHERE email = 'marco.roth1983@googlemail.com' AND role = 'member'"
            ))
    finally:
        await probe_engine.dispose()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async database session."""
    async with AsyncSessionLocal() as session:
        yield session
```

Everything else currently in `db.py` (the old `init_db()` function, lines 18-334 of the current file) is deleted. _Code block synchronized 2026-11-08 with the shipped implementation (commits 7e4bb80, 9dfc16d + cycle-2 surgical follow-ups): live code carries the `TEST_DATABASE_URL`-outside-pytest warning (password-masked) and the triple sentinel._

**Step 2: `backend/app/main.py` — delete the PLAN-021 block (lines 108-182)**, i.e. everything from `# PLAN-021 one-shot — remove in next release` down to the `await session.commit()` + closing `async with` block, inclusive. Also remove the now-unused imports `from app.db import AsyncSessionLocal` (line 26) and `from sqlalchemy import text` (line 29). The lifespan call `await init_db()` (lines 37-38) stays byte-identical.

**Step 3: Commit**

```bash
git add backend/app/db.py backend/app/main.py
git commit -m "feat(backend): replace init_db DDL pile with alembic upgrade runner"
```

---

### Task 4: Test harness — build schema via Alembic; drift guard replaces the ALTER guard [DONE]

**Depends on:** Task 3

**Files:**
- Modify: `backend/tests/conftest.py` (session `test_engine` fixture, ~lines 30-90)
- Rewrite: `backend/tests/test_db_migrations.py`
- Modify: `backend/tests/test_analysis_db.py:38-57` (drop the `init_db` monkeypatch)

**Step 1: `conftest.py` — replace the schema-rebuild block in the session `test_engine` fixture** (everything from `# Drop and recreate all tables` through the last mirror-ALTER / CREATE TABLE before `yield`) with:

```python
    # Rebuild the schema exclusively from the Alembic chain — the same path prod
    # takes. No create_all, no mirrored ALTERs.
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))

    os.environ["TEST_DATABASE_URL"] = test_db_url  # env.py AND init_db() read this
    from app.db import init_db  # noqa: PLC0415

    await init_db()  # fresh DB → alembic upgrade head (exercises the real runner)

    yield engine
    await engine.dispose()
```

The fixture's existing `engine = create_async_engine(test_db_url, echo=False)` line (`conftest.py:42`) stays — only the block from the `# Drop and recreate all tables` comment through the last mirror-ALTER / CREATE TABLE before `yield` is replaced by the above. Keep the rest of the file (env-var preamble, `db_session` fixture) unchanged. Two notes: (1) `DROP SCHEMA public CASCADE` also removes `alembic_version`, so every test session starts from a clean chain; (2) the fixture-local `from app.models import Base` (currently `conftest.py:40`) becomes unused by this change — delete it (F401).

**Step 2: Rewrite `backend/tests/test_db_migrations.py`:**

```python
"""Guard: ORM models and the Alembic chain must not drift.

Replaces the PLAN-031 init_db() ALTER guard. The conftest session fixture builds
the test schema via `alembic upgrade head`; this test then compares the migrated
schema against Base.metadata. A column added to a model without a migration fails
here — the same drift class that 500'd prod saved_searches in PLAN-031.
"""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext

from app.models import Base

pytestmark = pytest.mark.integration

# Objects the baseline manages by hand — no SQLAlchemy model exists for them
# (tables incl. their indexes are excluded via the table filter; the index on
# the ORM table user_favorites and its three snapshot columns need explicit
# entries). Exactly these are excluded — anything else that drifts trips the guard.
_HAND_MANAGED_TABLES = {"llm_models", "user_notification_prefs"}
_HAND_MANAGED_COLUMNS = {
    ("user_favorites", "last_known_is_sold"),
    ("user_favorites", "last_known_price_numeric"),
    ("user_favorites", "last_known_scraped_at"),
}
_HAND_MANAGED_INDEXES = {"ix_user_favorites_user_id"}


def _include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in _HAND_MANAGED_TABLES:
        return False
    if type_ == "column" and (obj.table.name, name) in _HAND_MANAGED_COLUMNS:
        return False
    if type_ == "index" and name in _HAND_MANAGED_INDEXES:
        return False
    return True


@pytest.mark.asyncio
async def test_upgrade_head_leaves_no_model_drift(test_engine):
    def _diff(sync_conn):
        ctx = MigrationContext.configure(
            sync_conn,
            opts={"compare_type": True, "include_object": _include_object},
        )
        return compare_metadata(ctx, Base.metadata)

    async with test_engine.connect() as conn:
        diffs = await conn.run_sync(_diff)

    assert diffs == [], f"Schema drift between models and migrations: {diffs}"
```

**Step 3: `test_analysis_db.py` — in `test_all_analysis_columns_present`, delete the `init_db` import + engine-swap block** (`from app.db import init_db`, `import app.db as db_module`, and the `original_engine = ...` try/finally) so the test only inspects the migrated schema:

```python
    @pytest.mark.integration
    async def test_all_analysis_columns_present(self, test_engine) -> None:
        """After alembic upgrade head the listings table has all PLAN-014 columns."""
        async with test_engine.connect() as conn:
            column_names: list[str] = await conn.run_sync(
                lambda sync_conn: [
                    col["name"]
                    for col in inspect(sync_conn).get_columns("listings")
                ]
            )

        for col in EXPECTED_ANALYSIS_COLUMNS:
            assert col in column_names, f"Missing column on listings table: {col}"

        for col in REMOVED_COLUMNS:
            assert col not in column_names, f"Column should have been dropped: {col}"
```

**Step 4: Commit**

```bash
git add backend/tests/conftest.py backend/tests/test_db_migrations.py backend/tests/test_analysis_db.py
git commit -m "test(backend): rebuild test schema via alembic upgrade; add drift guard"
```

---

_Code review closed 2026-11-08 (python, cycle 1): 1 HIGH + 3 MEDIUM + 3 LOW fixed; 1 additional 0001 downgrade defect caught by the mandated smoke test. See REVIEW_039._
_Code review closed 2026-11-08 (python, cycle 2): MINOR — all cycle-1 blockers verified resolved; 3 LOW fixed surgically (triple sentinel, credential-safe log, structural assertions), 2 items deferred to backlog. See REVIEW_039._

## Verification

**Verification executed 2026-11-08 — ALL STEPS PASSED** (CT host `webdev`, branch `plan/039_alembic_migrations` @ 12fe04f):
- Step 0: baselines listings=8018, llm_models=4, users=0; pre-deploy snapshot `backups/pre_plan039_2026-11-08.sql` (9.1 MB, local, gitignored).
- Step 1: `./deploy.sh` healthy; boot log proves the stamp path: `Pre-Alembic database detected — stamping 0001 + upgrade` → `stamp_revision -> 0001` → `upgrade 0001 -> 0002`.
- Step 2: `alembic current` = `0002 (head)`; idempotent restart clean; `/health` ok.
- Step 3: full backend suite **364 passed / 0 failed** (5:10 min on CT).
- Step 4: data intact (listings=8018, llm_models=4 vs step-0 baseline).
- Step 5: index convergence — canonical names only.
- Step 6: fresh-DB path: `upgrade head` from zero → 0001 → 0002, 12 tables; downgrade smoke `head → base → head` 3/3, 12 tables restored.
- Prod image: `Dockerfile.prod` builds and ships `alembic/` + `alembic.ini` (verified on CT).

**Incidents during verification (both resolved):**
1. Full-suite failure `test_log_plugin_receives_match` — REAL regression caught by this gate: `alembic/env.py` `fileConfig()` disabled every pre-existing logger (default `disable_existing_loggers=True`), silencing `app.*` plugin logging after any migration run (proven via probe: `logger.disabled == True` after the session fixture). Fixed in 12fe04f (`disable_existing_loggers=False`); suite green after re-run. Note: fix landed after code-review cycle 2 closed — 1-line standard fix, verified by the full suite, flagged to the Human.
2. Legacy duplicate indexes reappeared during step 5 — self-inflicted: a main-branch tree was synced to the CT for a pre-existing-check; the dev backend (bind mount + `--reload`) hot-reloaded to the old `init_db()` and recreated them. Data untouched (counts verified). Cleaned with exactly 0002's DDL. Lesson: never sync a non-branch tree to the CT while its backend runs with `--reload`.

Runs per the **Execution Environment** section: everything on the homelab dev CT via SSH — only `./deploy.sh` and the tar sync run locally. Frontend tests are out of scope (8 pre-existing failures tracked in `backlog.md`).

```bash
CT="ssh -o BatchMode=yes deploy@192.168.2.183"
CC() { $CT "cd /opt/rcn-scraper && docker compose -f docker-compose.yml -f docker-compose.ct.yml --env-file .env $1"; }

# 0. Capture pre-migration baselines — BEFORE the first boot of the new backend
#    (a post-migration snapshot could not prove data survived the migration)
CC "exec -T db psql -U rcscout -d rcscout -tc 'SELECT COUNT(*) FROM listings;'"
CC "exec -T db psql -U rcscout -d rcscout -tc 'SELECT COUNT(*) FROM llm_models;'"
#    + full pre-deploy snapshot of the dev DB (cheap insurance, local file, not committed)
CC "exec -T db pg_dump -U rcscout rcscout" > backups/pre_plan039_$(date +%F).sql
ls -la backups/pre_plan039_*.sql

# 1. Deploy the new backend to the dev CT (existing PLAN_010 path: build + up + health)
./deploy.sh
#    expect: "healthy: http://192.168.2.183:4200/"
CC "logs backend" 2>&1 | grep -iE "stamping|alembic|upgrade"
#    expect: "Pre-Alembic database detected — stamping 0001 + upgrade (schema current)"

# 2. Chain state + idempotent re-boot
CC "exec -T backend alembic current"                 # expect: 0002 (head)
CC "restart backend"                                 # boots clean, no migration errors
sleep 10 && CC "logs --since 1m backend" 2>&1 | grep -iE "error|traceback" || echo OK

# 3. Full backend suite (running container is the new image after the deploy)
CC "exec -T backend pytest tests/ -v"
#    expect: all green, incl. the rewritten drift guard + analysis-column tests

# 4. Data intact
CC "exec -T db psql -U rcscout -d rcscout -tc 'SELECT COUNT(*) FROM listings;'"
CC "exec -T db psql -U rcscout -d rcscout -tc 'SELECT COUNT(*) FROM llm_models;'"
#    counts unchanged vs the step-0 baseline

# 5. Index convergence (0002 ran for real on the CT via stamp-at-0001)
CC "exec -T db psql -U rcscout -d rcscout -Atc \"SELECT indexname FROM pg_indexes WHERE tablename IN ('push_subscriptions','login_events') ORDER BY 1\""
#    expect canonical names only: ix_push_subscriptions_user_id, ix_login_events_user_id,
#    ix_login_events_logged_in_at — no ix_push_subscriptions_user / idx_login_events_*

# 6. Fresh-database path (scratch DB on the CT, full chain from zero)
CC "exec -T db psql -U rcscout -c 'DROP DATABASE IF EXISTS rcscout_fresh; CREATE DATABASE rcscout_fresh;'"
CC "run --rm --no-deps -e TEST_DATABASE_URL=postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_fresh backend alembic upgrade head"
#    Downgrade smoke test (review cycle 1 HIGH-1): the full chain must reverse cleanly —
#    non-ORM dependents (user_notification_prefs FK, llm_models, user_favorites extras)
#    drop before the autogenerated drops.
CC "run --rm --no-deps -e TEST_DATABASE_URL=postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_fresh backend alembic downgrade base"
CC "run --rm --no-deps -e TEST_DATABASE_URL=postgresql+asyncpg://rcscout:rcscout_dev@db:5432/rcscout_fresh backend alembic upgrade head"
CC "exec -T db psql -U rcscout -d rcscout_fresh -Atc 'SELECT tablename FROM pg_tables WHERE schemaname=\"public\" ORDER BY 1'"
#    expect exactly 12 rows: the 9 ORM tables + llm_models + user_notification_prefs
#    (the 2 non-ORM tables) + alembic_version
CC "exec -T db psql -U rcscout -c 'DROP DATABASE IF EXISTS rcscout_fresh;'"
```

**Prod (out of scope, for the record):** next release boot stamps the VPS DB at `0001` and upgrades — `0002` drops the two redundant legacy duplicate indexes and renames `idx_login_events_logged_in_at` (sentinel triple present; verified 2026-11-08: prod DB user `rcscout` is superuser, so the stamp/DDL path is fully privileged). No manual step. Risk window: if prod were ever behind on the old ALTER chain, stamping would skip the missing objects — the sentinel check routes such a DB to the upgrade path, which fails loudly instead of silently mis-stamping.

---

### Task 5: Doc updates + ticket closure [DONE] — **GATED: run only after successful Verification and Human confirmation of the announcement**

**Files:**
- Modify: `docs/architektur.md` (Tech Stack table + new section "Database Migrations (Alembic)")
- Modify: `CHANGELOG.md` (Unreleased entry, mirror the format of the latest release section)
- Modify: `docs/limitations.md` (add PLAN-021 removal note; no entries to remove — none cover the old ALTER pile)

**Content (concise, mirror existing doc voice):**
- `architektur.md` Tech Stack: `| Migrations | Alembic (async env, run at startup via lifespan) |`
- `architektur.md` new section: schema changes go through `backend/alembic/versions/`; `init_db()` = stamp-at-0001-then-upgrade for pre-Alembic DBs, `upgrade head` for fresh DBs; drift guard `test_db_migrations.py` fails when a model changes without a migration; baseline `0001` + index alignment `0002`; owner promotion stays boot-time (fresh-install semantics).
- `limitations.md` new entry: "PLAN-021 boot-time model_type normalization removed (PLAN-039)" — residual dirty values are not re-clamped; extractor (PLAN-038 strict schema) writes normalized values.
- `limitations.md` further PLAN-039 entries (review cycle 1, deferred-by-decision items):
  - Rollback to a pre-PLAN-039 image after the stamp bootstrap recreates the legacy duplicate indexes (`ix_push_subscriptions_user`, `idx_login_events_*` via the old `init_db()` raw SQL) and they persist — accepted, cosmetic (identical btree definitions, one extra write overhead each).
  - The stamp bootstrap (`init_db()` version-table probe → stamp+upgrade) is not concurrency-safe — single-instance deployment assumption; a pg advisory lock is only needed at scale-out.
  - Backlog note: drift-guard `compare_server_default` triage (review SUGGESTION-1) — deferred as YAGNI at this scale; revisit if a server_default drift ever ships silently.
  - `alembic downgrade base` drops all tables as real DDL — on stamped databases (stamp ≠ applied 0001) that means data loss. Never run downgrades against `rcscout`; downgrades are for scratch/test databases only. Documented in the limitations entry.
  - Backlog note: automate the downgrade smoke test (`downgrade base` → `upgrade head`) as an integration test (review cycle-2 SUGGESTION-1) — deferred: session-scoped fixture ordering makes it non-trivial; the manual Verification step guards the release path for now.
- `CHANGELOG.md`: Alembic migration chain replaces boot-time ALTER pile; existing environments are stamped at `0001` and migrated to head (0002 index renames); breaking: failed migrations abort startup.

**Commit:**

```bash
git add docs/architektur.md docs/limitations.md CHANGELOG.md
git commit -m "docs: PLAN-039 — alembic migration docs, changelog, ticket closure"
```

Then archive per pipeline (plan + review file to `docs/archive/`) after Human confirms completion.
