# RC-Markt Scout — Design System

> Extracted from shipped code (`frontend/`) in Mode A (extract-then-confirm) and approved by the Human on 2026-12-20.
>
> **Maintenance rule:** Changes to tokens or components must update this document in the same change.

## Identity

RC-Markt Scout is an invite-only Kleinanzeigen-style PWA for RC model enthusiasts. The visual direction is **Aurora Dark** — deep midnight navy surfaces (`#0f0f23`), translucent glassmorphism cards (`rgba(15, 15, 35, 0.6)` with `backdrop-filter: blur(20px)`), subtle hairline borders, and indigo/violet/teal/amber accents that keep listing photos and prices readable on both desktop and mobile viewports.

## Tokens

### Colors

Defined in `frontend/tailwind.config.js:7-26` (and used via inline styles/classes across components):

| Token | Value | Purpose | Source |
|---|---|---|---|
| `aurora.deep` | `#0f0f23` | Page & modal canvas background | `frontend/tailwind.config.js:11`, `frontend/src/components/ListingDetailModal.tsx:68` |
| `aurora.card` | `rgba(15, 15, 35, 0.6)` | Glassmorphism card surface | `frontend/tailwind.config.js:12`, `frontend/src/pages/DetailPage.tsx:405` |
| `aurora.elevated` | `rgba(255, 255, 255, 0.05)` | Elevated control / chip fill | `frontend/tailwind.config.js:13` |
| `aurora.border` | `rgba(255, 255, 255, 0.08)` | Default card/panel hairline border | `frontend/tailwind.config.js:14` |
| `aurora.border-hover` | `rgba(255, 255, 255, 0.15)` | Hover hairline border | `frontend/tailwind.config.js:15` |
| `aurora.text-primary` | `#F8FAFC` | Primary headings & titles | `frontend/tailwind.config.js:16` |
| `aurora.text-secondary` | `rgba(248, 250, 252, 0.65)` | Body copy & metadata | `frontend/tailwind.config.js:17` |
| `aurora.text-muted` | `rgba(248, 250, 252, 0.35)` | Labels, timestamps, section headers | `frontend/tailwind.config.js:18` |
| `aurora.indigo` | `#6366F1` | Primary brand accent / active focus | `frontend/tailwind.config.js:19` |
| `aurora.violet` | `#A78BFA` | Interactive hover / update job pill | `frontend/tailwind.config.js:20`, `frontend/src/components/ScrapeLog.tsx:76` |
| `aurora.pink` | `#EC4899` | Destructive / error / sold alert | `frontend/tailwind.config.js:21`, `frontend/src/components/ScrapeLog.tsx:135` |
| `aurora.teal` | `#2DD4BF` | Secondary accent / regular job pill | `frontend/tailwind.config.js:22`, `frontend/src/components/ScrapeLog.tsx:130` |
| `aurora.price` | `#FDE68A` | Listing price highlight (warm amber) | `frontend/tailwind.config.js:23` |
| `aurora.badge-new` | `#34D399` | New listing / positive status badge | `frontend/tailwind.config.js:24` |
| `aurora.glow-indigo` | `rgba(99, 102, 241, 0.15)` | Ambient glow & active tint | `frontend/tailwind.config.js:25` |

### Typography

- **Font family:** `Inter`, sans-serif (`frontend/src/index.css:1,13`, `frontend/tailwind.config.js:6`), weights `400`, `500`, `600`, `700`, `800` loaded via Google Fonts.
- **Scale:** Mobile-first Tailwind defaults — page/detail titles `text-xl sm:text-2xl font-bold` (`frontend/src/pages/DetailPage.tsx:414`), section headings `text-xs font-semibold uppercase tracking-wider` (`frontend/src/pages/DetailPage.tsx:200`), body/card copy `text-sm`, metadata/timestamps `text-xs`.

### Radii & Shadows

- **Card radius:** `rounded-2xl` / `card: 16px` (`frontend/tailwind.config.js:28`, `frontend/src/pages/DetailPage.tsx:403`).
- **Inner media / control radius:** `rounded-xl` (12px) for hero images and popovers (`frontend/src/pages/DetailPage.tsx:425`, `frontend/src/components/ScrapeLog.tsx:96`), `rounded-lg` (8px) for icon buttons, `rounded-full` for pills/chips (`frontend/src/pages/DetailPage.tsx:385`).
- **Shadows:**
  - `aurora-card`: `0 0 60px rgba(99,102,241,0.06), 0 4px 16px rgba(0,0,0,0.2)` (`frontend/tailwind.config.js:32`)
  - `aurora-hover`: `0 0 30px rgba(99,102,241,0.12), 0 8px 24px rgba(0,0,0,0.25)` (`frontend/tailwind.config.js:33`)

### Motion & Scroll Stability

- **Scrollbar gutter:** `html { scrollbar-gutter: stable; }` prevents horizontal shift when modals toggle `overflow: hidden` (`frontend/src/index.css:6-10`).
- **Card hover:** `.card-transition` (`180ms ease-out`, `translateY(-2px)` + `aurora-hover`, `frontend/src/index.css:16-22`).
- **Skeleton shimmer:** `.shimmer` gradient `#1a1a2e` → `#252540` → `#1a1a2e`, `1.4s infinite` (`frontend/src/index.css:24-37`).
- **Ambient background:** `aurora-drift` (`10s ease-in-out infinite alternate`, `frontend/tailwind.config.js:36-43`).

### Z-Index Layers

Verified across `frontend/src/components/*.tsx` and `frontend/src/pages/*.tsx`:

| Layer | Class | Components |
|---|---|---|
| Base overlays & card badges | `z-10`, `z-20` | `AuroraBackground` (`:33`), `ListingCard` (`:81–127`), `FavoriteCard` (`:115–119`), `FavoritesPage` (`:287`) |
| Sticky bars & headers | `z-30` | `PlzBar` (`:237`), `FilterPanel` (`:361`), `ListingsPage` (`:288`) |
| Drawer / popover backdrops | `z-40` | `FilterPanel` (`:69`), `ComparablesModal` (`:108,136`) |
| Modals, dropdowns, mobile nav | `z-50` | `CategoryModal` (`:72`), `ComparablesModal` (`:113,140`), `FavoritesModal` (`:303`), `FilterPanel` (`:82`), `InstallPrompt` (`:74`), `MobileFooter` (`:68`), `PlzBar` (`:356,589`), `ScrapeLog` (`:96`), `LoginPage` (`:159,164`) |
| Full-screen listing detail modal | `z-[60]` | `ListingDetailModal` (`:67`) |
| Confirmation dialogs (topmost) | `z-[70]` | `ConfirmDialog` (`:129`) |

## Components

### Pages (`frontend/src/pages/`)
- `ListingsPage.tsx` — main browse view with sticky filter/search bar, infinite-scroll card grid, and category modal trigger.
- `DetailPage.tsx` — full listing detail (responsive `sm:flex-row` hero with `sm:w-2/5` image column, description, comparables trigger, author listings grid, share/favorite/sold actions).
- `FavoritesPage.tsx` — user favorites grid with status indicators.
- `ProfilePage.tsx` — user account overview and `NotificationsPanel`.
- `LoginPage.tsx` — Google SSO entry screen and unapproved-account feedback.

### Shared Components (`frontend/src/components/`)
- **Layout & Navigation:** `AuroraBackground`, `PlzBar`, `MobileFooter`, `Pagination`.
- **Listing Display:** `ListingCard`, `FavoriteCard`.
- **Filtering & Discovery:** `FilterPanel`, `CategoryModal`, `ComparablesModal` (desktop: `position: fixed` viewport-relative popover clamped to 8px vertical / 16px horizontal viewport margins; mobile: bottom sheet).
- **Modals & Dialogs:** `ListingDetailModal` (full-screen overlay with `overflow: hidden` scroll-lock and `Escape` close), `FavoritesModal`, `ConfirmDialog`.
- **Notifications & PWA:** `NotificationsPanel`, `InstallPrompt`, plus `FirstStartPushPrompt` (`frontend/src/notifications/`).
- **Admin-only UI:** `ScrapeLog` (renders `null` for non-admin roles).

## Patterns

- **Glassmorphism surfaces:** Dark translucent fills (`rgba(15, 15, 35, 0.6)`–`0.9`), `backdropFilter: blur(20px) saturate(1.2)`, `1px solid rgba(255, 255, 255, 0.08)` borders.
- **Modal routing with state preservation:** Clicking a card opens `ListingDetailModal` (`z-[60]`) over the background route while preserving scroll position via `overflow: hidden` on `<html>` and `overscroll-behavior: contain`; pressing `Escape` closes via `navigate(-1)` (or `navigate('/', { replace: true })` on direct hit).
- **Mobile-first responsive grids:** Cards stack `grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4`.
- **Role-gated chrome:** Admin-only widgets (`ScrapeLog`) check `useAuth().user?.role === 'admin'` and render nothing for members.
- **No external UI library:** Pure Tailwind CSS 3 utilities + inline SVG icons (no shadcn/ui, Mantine, or Lucide).

## Mockups

This repo is not factory-onboarded and is a personal hobby PWA. Static HTML mockups are **optional** — used only when prototyping non-trivial layout or filter changes; once implemented, mockups are archived under `docs/archive/`.

## Open Items

- **OFFEN (low-priority cleanup):** Legacy light-theme tokens `brand` (`#2563EB`) and `surface` (`#F5F5F7`) still exist in `frontend/tailwind.config.js:8-9` and `shadow.card` / `shadow.card-hover` at `:30-31`. Keep until verified unused, then remove in a dedicated cleanup ticket.
- **OFFEN (tracked in `docs/backlog.md` as `PUSH-02`):** `FirstStartPushPrompt` (`bottom-[140px]`) and `InstallPrompt` (`bottom-[72px]`) can overlap on very short mobile viewports.
