# RC-Markt Scout — Product Definition

> **Personal hobby project, invite-only.** Access is gated by Google SSO with an
> admin approval whitelist — multiple authenticated users, but no public signup.
> Roles: `member` (read-only browsing + saved searches/favorites/push) and `admin`
> (user approval, DSGVO hard-delete, metrics dashboard, LLM cascade management).
> Keep it simple — no enterprise concerns beyond this auth/approval gate.

## Vision

A web application that scrapes RC model listings from rc-network.de, enriches them with geolocation data, and presents them in a clean, Kleinanzeigen-style interface with distance-based filtering and category selection.

## Problem

Browsing rc-network.de "Biete" forums is tedious: listings don't show location in the overview, forcing users to open each one individually and manually look up distances via Google Maps.

## Target User

The project owner and a small invite-only group of approved RC model enthusiasts looking for used RC equipment within a reasonable travel distance.

## Components

| Component | Description |
|-----------|-------------|
| PWA (`rcn-scout.d2x-labs.de`) | User-facing React app — listing browse, search, favorites, saved searches, web push |
| Admin / Analytics | The admin/analytics surface for rcn is the central **d2x-control-plane cockpit** (`admin.d2x-labs.de`). It calls rcn's `/api/admin/*` endpoints via RS256/JWKS JWT auth over the private `d2x-internal` Docker network (PLAN-036). The standalone `admin/` SPA (built in PLAN-034, subdomain `admin.rcn-scout.d2x-labs.de`) was **retired in PLAN-037** — never deployed, superseded before launch. The `admin/` directory has been removed from the repo. |
| Backend | FastAPI service — scraper, API, Google OAuth, admin endpoints, web push dispatch |
| Database | PostgreSQL 16 — listings, users, saved searches, favorites, push subscriptions |

> Note: The PWA previously contained `/admin` and `/admin/users` routes; these were removed in PLAN-034. The standalone `admin/` SPA (PLAN-034) was never deployed and was retired in PLAN-037. Admin access is via the d2x-control-plane cockpit.

## Core Features

### F1: Listing Scraper
- Scrape listing overview pages from all 7 "Biete" categories on rc-network.de (sequentially, 2s delay between requests)
- Supported categories: Flugmodelle, Schiffsmodelle, Antriebstechnik, RC-Elektronik & Zubehör, RC-Cars & Funktionsmodelle, Einzelteile & Sonstiges, Zu verschenken
- For each listing, fetch the detail page and extract:
  - Title
  - Price (`Preis:` field)
  - Condition (`Zustand:` field)
  - Shipping (`Versandart/-kosten:` field)
  - Location (`Artikelstandort:` field — format: `PLZ, City`)
  - Description text
  - Images (thumbnail URLs)
  - Link to original listing
  - Author name
  - Post date
- Handle pagination automatically

### F2: Geolocation & Distance
- Map extracted PLZ to coordinates using an offline German PLZ database
- User sets a reference location (PLZ input)
- Calculate distance (Haversine formula) from reference to each listing
- Display distance per listing

### F3: Listing Display
- Card-based layout similar to Kleinanzeigen/eBay
- Each card shows: thumbnail, title, price, condition, city, PLZ, distance, post date
- Click-through to full detail view with all images, full description, and link to original listing

### F4: Search & Filter
- Filter by maximum distance (km radius)
- Filter by category (on first visit: category picker modal; persisted in localStorage)
- Sort by: distance, price, date
- Text search across title and description

### F5: Web Push Alerts (active)

- Per-user opt-in via `/profile` notifications panel.
- Trigger: new listing matches for any **active** SavedSearch (existing pipeline via `notification_registry.dispatch(MatchResult)`).
- Also delivers favorites status changes (sold / price / deleted) via the favorites sweep.
- Multi-device: each browser install registers its own subscription; devices removable individually.
- Sole notification channel — Telegram was removed in PLAN-027.
- iOS: requires PWA install (Add to Home Screen) — see `limitations.md`.

## Scope Boundaries

- **In scope:** All 7 "Biete" category subforums on rc-network.de, secondary eBay Browse API used listings (PLAN-023), LLM attribute extraction & comparables, invite-only Google SSO user accounts with saved searches/favorites/Web Push.
- **Out of scope:** Other rc-network.de sections (e.g. "Suche"), public self-signup, buying/messaging through our app.
- **Scraping ethics:** Respect robots.txt, rate-limit requests, cache aggressively, include User-Agent identification.

## Entities

### Listing
- `id` (internal)
- `external_id` (thread ID from rc-network.de — globally unique across all forums)
- `category` (one of the 7 category keys)
- `url` (original listing URL)
- `title`
- `price` (nullable — not all listings have a price)
- `condition` (nullable)
- `shipping` (nullable)
- `description`
- `images` (list of URLs)
- `author`
- `posted_at`
- `plz`
- `city`
- `latitude`
- `longitude`
- `scraped_at`

### UserLocation (ephemeral, stored client-side)
- `plz`
- `latitude`
- `longitude`
