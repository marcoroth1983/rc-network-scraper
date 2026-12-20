# 01 — Fix 7 Verified HIGH Bugs from Full Code Audit

Status: resolved
Route: Single ready ticket (bounded bug fixes, no schema/architecture changes)
Owner: Marco

## Requirement

Fix all 7 verified HIGH bugs discovered during the full backend + frontend code audit (0 CRITICAL found):

### Backend (4 HIGH)
1. **B1 — Blind SSRF via unvalidated Web Push `endpoint`** (`backend/app/api/notifications.py`):
   - Validate `CreateSubscriptionDto.endpoint` to require `https://`, a public multi-label hostname (reject `http://`, IP literals, `localhost`, `.local`, `.internal`, single-label Docker service hostnames like `backend` or `fcm`), max length 2048.
   - Update existing test fixtures using single-label `https://fcm/...` and add explicit SSRF rejection tests.
2. **B2 — Broken savepoint rollback in `check_new_matches()`** (`backend/app/services/search_matcher.py`):
   - Move `try:` outside `async with session.begin_nested():` and `await session.commit()` inside the `try` block so DB errors cleanly roll back the savepoint without aborting the loop.
3. **B3 — Saved-search matcher ignores `is_sold`, `price_min`, `price_max`** (`backend/app/services/search_matcher.py`):
   - Filter out sold listings (`Listing.is_sold.is_(False)`) unless `saved_search.only_sold` is true, and apply `price_min` / `price_max` bounds when set. (Note: LLM-extracted fields are populated asynchronously after Phase 1, so post-analysis matching is tracked separately in issue `02-medium-audit-backlog.md`.)
4. **B4 — Unbounded `price_numeric` overflows `Numeric(10, 2)`** (`backend/app/scraper/orchestrator.py`, `backend/app/analysis/job.py`):
   - Cap parsed `price_numeric` and LLM `price_euros` to `0 < val < 10_000_000` (returning `None` / skipping otherwise) so malformed 9+ digit numbers cannot raise `NumericValueOutOfRangeError` and crash Phase 1 or the analysis job.

### Frontend (3 HIGH)
5. **F1 — Deleting current device's push subscription permanently strands UI** (`frontend/src/components/NotificationsPanel.tsx`):
   - When deleting the subscription matching `state.endpoint` (`state.status === 'granted-subscribed'`), call `unsubscribeCurrent()` so browser push state transitions back to `granted-no-subscription`, then `reloadSubs()`, with `.catch()` error handling.
6. **F2 — `DetailPage` fetch race condition + secondary author-listings error wipes listing** (`frontend/src/pages/DetailPage.tsx`):
   - Guard `useEffect([id])` with a `cancelled` flag and isolate `getListingsByAuthor` in its own `.catch(() => {})` so stale responses and secondary errors never overwrite the loaded listing.
7. **F3 — `ComparablesModal` desktop popover adds `window.scrollY`/`scrollX` to `position: fixed`** (`frontend/src/components/ComparablesModal.tsx`):
   - Compute viewport-relative `top` and `left` without `+ window.scrollY` / `+ window.scrollX`, clamped within viewport margins.

## Acceptance Criteria

1. All 7 fixes are implemented cleanly without changing DB schemas or external API contracts.
2. Unit tests cover the fixes; frontend `npm run build` and full `npx vitest run` pass (`0` failures); backend files pass `python -m py_compile` (and full `pytest` in GitHub Actions CI after merge/push).
3. Independent `d2x-llm-proxy` review passes (`0 CRITICAL`, `0 HIGH` on Standards and Requirements).
