# RC-Markt Scout — Domain Glossary

Single-context domain vocabulary for `rcn-scraper`. Use these canonical terms in code, issues, specs, and tests.

| Term | Canonical Meaning | Code / Table Reference |
|---|---|---|
| **Listing** | A single classified RC model ad scraped from a supported source, enriched with geodata and optional LLM attributes. | `listings` (`backend/app/models.py`) |
| **External ID** | Globally unique source identifier for a listing (e.g. XenForo thread ID on rc-network.de, or prefixed eBay item ID) used for deduplication and upsert. | `listings.external_id` |
| **Source** | Origin marketplace of a listing: rc-network.de (primary) or eBay Browse API (`ebay`, secondary, PLAN-023). | `backend/app/scraper/` |
| **Category** | One of the 7 canonical "Biete" category keys (`flugmodelle`, `schiffsmodelle`, `antriebstechnik`, `rc-elektronik`, `rc-cars`, `einzelteile`, `verschenken`). | `CATEGORIES` (`backend/app/config.py`) |
| **PLZ Geodata** | Offline postal code → `(latitude, longitude)` lookup table seeded from CSV (`plz_de.csv` + international seed), queried in PostgreSQL rather than loaded in memory. | `plz_geodata` (`backend/app/seed_plz.py`, `seed_intl.py`) |
| **Reference Location** | User-selected German PLZ (stored client-side in `localStorage`) used to compute Haversine distance to listings. | `frontend/src/components/PlzBar.tsx` |
| **Sold** | Listing marked as sold (detected by Phase 2 recheck or manual toggle). Hidden by default in `GET /api/listings` unless `only_sold` is requested. | `listings.is_sold` |
| **Outdated** | Listing with `posted_at` older than 8 weeks; retained in history (`is_outdated = TRUE`) rather than deleted. Hidden by default unless `show_outdated` is requested. | `listings.is_outdated` |
| **LLM Analysis** | Structured attribute extraction (`model_type`, `model_subtype`, `drive_type`, `wingspan_mm`, `manufacturer`, `model_name`, `attributes`) via OpenRouter. | `backend/app/analysis/extractor.py` |
| **LLM Cascade** | Dynamic ordered list of free-tier OpenRouter models in `llm_models`, with automatic failure cooldown and paid fallback model. | `llm_models` (`backend/app/analysis/`) |
| **Comparables** | Up to 30 listings in the same category matching hard attributes (`model_type`, `model_subtype`, `drive_type`, `wingspan_mm` ±25 %, NULL-tolerant), including sold/outdated items. No median/similarity score. | `GET /api/listings/{id}/comparables` |
| **Saved Search** | Per-user persistent filter definition (category, keywords, PLZ/radius, attributes) evaluated after scrapes to trigger Web Push alerts. | `saved_searches` (`backend/app/api/routes.py`) |
| **MatchResult** | Payload emitted when new listings match an active Saved Search, dispatched through `notification_registry`. | `backend/app/notifications/base.py` |
| **Favorite** | User-pinned listing (`user_favorites`) with `last_known_*` snapshot columns used to detect status/price/deletion changes. | `user_favorites` |
| **Favorites Sweep** | Periodic background job (`fav_sweep.py`) that compares pinned favorites against current listing state, dispatches Web Push on changes, and advances snapshots. | `backend/app/notifications/fav_sweep.py` |
| **Web Push Subscription** | Per-device browser push endpoint (`push_subscriptions`, `ON DELETE CASCADE` on user). Sole notification channel (Telegram removed in PLAN-027). | `push_subscriptions` (`backend/app/notifications/web_push_plugin.py`) |
| **Approval Whitelist** | Invite-only access gate (`users.is_approved`). Google OAuth creates unapproved accounts by default; an admin must approve before business routes accept the session. | `users.is_approved` (`backend/app/api/auth.py`) |
| **Cockpit Dual-Auth** | Admin API authentication (`require_any_admin`) accepting either an approved admin session cookie (break-glass) or a short-lived RS256/JWKS JWT from `d2x-control-plane` over `d2x-internal`. | `backend/app/cockpit_auth.py`, `backend/app/api/admin.py` |
