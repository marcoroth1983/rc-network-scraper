# 02 — Medium Audit Findings Backlog (Backend + Frontend)

Status: open
Owner: Marco

## Backend MEDIUM Findings
- **M-B1:** Phase 2 `_RECHECK_SQL` in `backend/app/scraper/orchestrator.py` lacks `AND source = 'rcnetwork'` (scrapes eBay URLs with XenForo parser); `recheck_ebay_sold()` is unscheduled; `EBAY_CATEGORY_MAP` uses `"rc-teile"` outside `CATEGORY_KEYS`.
- **M-B2:** `fav_deleted` in `backend/app/notifications/fav_sweep.py` is mathematically unreachable (`scraped_at >= last_known_scraped_at` always holds).
- **M-B3:** `analyze_listing()` in `backend/app/analysis/extractor.py` leaks an `AsyncOpenAI` (`httpx.AsyncClient`) per call (needs `async with`).
- **M-B4:** `send_web_push_to_user()` in `backend/app/notifications/web_push_plugin.py` only catches `WebPushException`, so malformed key/URL errors abort delivery to other devices.
- **M-B5:** Missing bounds on `SavedSearchCreate`/`SavedSearchUpdate` (`search` max_length, `max_distance` range) and `wingspan_mm` regex (`^[0-9]+$` can overflow `INT4` in `get_comparables`).
- **M-B6:** `GET /api/listings` loads all rows into memory on `sort=price`/`distance`/`max_distance`.
- **M-B7:** Post-analysis saved-search matching for LLM-extracted criteria (`model_type`, `model_subtype`, `drive_type`, `completeness`, `shipping_available`).

## Frontend MEDIUM Findings
- **M-F1:** `ListingsPage.tsx:106-107` checks `filter.price_min == null` on string `""` — clearing all filters never calls `onClearActiveSavedSearch()`.
- **M-F2:** Stacked modal `Escape` key closes both inner dialog (`ConfirmDialog`/`ComparablesModal`) and parent modal (`ListingDetailModal`/`FavoritesModal`).
- **M-F3:** Unhandled promise rejections on `handleToggleSold`/`handleToggleFavorite`/`markViewed`, and separate `useSavedSearches` instance in `FavoritesPage.tsx` desyncs mobile unread badge.
- **M-F4:** `ScrapeLog` polls `/api/scrape/log` every 60s for non-admin users and duplicates `/api/auth/me`.
- **M-F5:** `nginx.conf` overwrites `X-Forwarded-Proto` with `$scheme` (`http`) and omits `Content-Security-Policy` / `Permissions-Policy`; scraped `href`s lack `https?://` scheme guard.
- **M-F6:** 2 pre-existing ESLint errors (`ConfirmDialog.tsx:263`, `useListings.ts:33`) + dead code (`useListings()`, `Pagination.tsx`, `startScrape`, `getScrapeStatus`).
