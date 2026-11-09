# Changelog

## [Unreleased]

### Changed

- **Datenbank-Schema über Alembic:** Schema-Änderungen laufen nicht mehr als `ALTER TABLE`-Sammlung beim jedem Start, sondern über eine versionierte Alembic-Migrationskette. Bestehende Datenbanken werden beim ersten Start automatisch übernommen, frische bauen die Kette von Null auf. Fehlgeschlagene Migrationen stoppen den Start laut, statt still weiterzulaufen (PLAN-039).

## [2.11.0] - 2026-08-10

### Fixed

- **Filter nach Modelltyp funktioniert wieder:** Seit Ende Mai wurden neue Anzeigen nicht mehr automatisch analysiert, wodurch Hubschrauber, Flugzeuge und Segler keinem Typ mehr zugeordnet waren und die Typ-Filter leer blieben. Die Analyse läuft wieder, und die betroffenen Anzeigen werden nachträglich eingeordnet (PLAN-038).
- **Nachträgliche Einordnung großer Anzeigenmengen funktioniert wieder:** Der Weg, mit dem viele Anzeigen auf einmal nachanalysiert werden, war durch einen Formatfehler in der Datenübergabe blockiert und wich auf ein schwächeres Ersatzverfahren aus. Das betraf nur diesen Sammel-Weg, nicht die laufende Analyse neuer Anzeigen (PLAN-038).
- **Abgebrochene Suchläufe:** Eine einzelne Anzeige mit fehlerhafter Bildadresse konnte den kompletten Durchlauf stoppen, sodass ganze Kategorien nicht mehr aktualisiert wurden. Fehlerhafte Bilder werden jetzt übersprungen (PLAN-038).
- **Merkliste-Stern überlagerte den Filter-Button:** In der mobilen Ansicht lag der Stern einer Anzeige über der Suchleiste (PLAN-038).

## [2.10.0] - 2026-07-23

### Changed

- **Admin/Analytics zentralisiert:** Der Admin-Bereich läuft nicht mehr als eigene rcn-Anwendung, sondern über das zentrale **d2x-control-plane-Cockpit** (`admin.d2x-labs.de`). Das Cockpit spricht rcn's Admin-API server-zu-server über ein privates internes Netz an, abgesichert per kurzlebigem RS256/JWKS-Token (kein geteiltes Passwort, PLAN-036). Die nie ausgelieferte Standalone-Admin-Console (`admin.rcn-scout.d2x-labs.de`) wurde vollständig entfernt (PLAN-037).

### Fixed

- **Deploy-Pipeline zuverlässig:** Releases werden jetzt tatsächlich ausgeliefert. Die Server-Konfiguration wird beim Deploy mitsynchronisiert, Backend- und Frontend-Image werden atomar auf dieselbe Version gepinnt, und ein Deploy gilt nur als erfolgreich, wenn die neuen Images auch wirklich laufen — das frühere „grün, obwohl nichts deployt wurde" ist behoben (PLAN-037).

## [2.9.1] - 2026-07-17

### Added

- **Cookielose Zugriffsstatistik (Umami) auf der öffentlichen Seite** — anonyme, selbst gehostete Reichweitenmessung ohne Cookies (Server in Deutschland), keine IP-Speicherung, keine geräteübergreifenden Profile.
- Datenschutzerklärung um den Abschnitt „Reichweitenmessung" ergänzt sowie Impressum-Link (Weiterleitung auf `d2x-labs.de/impressum.html`) im Footer der Login-Seite.

---

## [2.9.0] - 2026-06-18

### Added

**Eigenständige Admin-Konsole „RC-Scout Ops" (PLAN-034)**
- Der komplette Admin-Bereich läuft jetzt als separate Desktop-Anwendung auf einer eigenen Subdomain (`admin.rcn-scout.d2x-labs.de`) — getrennt von der Endnutzer-App, aber gegen dasselbe Backend. Eigener Google-Login, Zugang nur für Administratoren.
- Neues, dunkles „Ops-Console"-Design (Sidebar-Navigation, Übersicht/Metriken/LLM-Kaskade/Nutzer), desktop-orientiert und zugleich mobil nutzbar.
- Metriken (Kennzahlen-Kacheln + Verlaufs-Graphen 7/30/90 Tage), LLM-Kaskade (Status-Tabelle mit Aktiv/Pausiert/Inaktiv + Countdown) und Nutzer-Verwaltung (Freischaltung, Löschen, Aktivitäts-Analyse) — wie zuvor, nur in der neuen Konsole.

### Changed

- Die Anmelde-Session gilt jetzt über Subdomains hinweg (Cookie-Domain), damit die Admin-Konsole dieselbe Anmeldung nutzen kann.

### Removed

- **Breaking:** Der Admin-Bereich (`/admin`, `/admin/users`) wurde aus der Endnutzer-App (PWA) entfernt — er ist ausschließlich über die neue Admin-Konsole erreichbar. Bestehende Anmeldungen werden beim ersten Deploy einmalig ungültig (einmal neu per Google anmelden).

---

## [2.8.0] - 2026-06-14

### Added

**Admin-Dashboard mit Nutzungs-Metriken (PLAN-033)**
- Der Admin-Bereich (`/admin`) zeigt jetzt ein Dashboard: Kennzahlen-Kacheln (Nutzer gesamt/freigeschaltet/aktiv, Annoncen, Favoriten, gespeicherte Suchen) und Verlaufs-Graphen über 7/30/90 Tage — neue Annoncen pro Tag, verkaufte pro Tag, neue Nutzer, Logins und Benachrichtigungen.
- Die Benutzer-Verwaltung ist auf eine eigene Seite (`/admin/users`) umgezogen, erreichbar über eine Karte im Dashboard.
- Pro Nutzer gibt es einen Analyse-Dialog mit Aktivitätswerten: gespeicherte Suchen, Favoriten, Push-Geräte, Logins gesamt und in den letzten 30 Tagen, Registriert- und Zuletzt-gesehen-Datum.
- Accounts lassen sich jetzt vollständig löschen (DSGVO) — inklusive aller zugehörigen Daten (Suchen, Favoriten, Geräte). Das eigene Konto ist davor geschützt.

### Changed

- Logins werden jetzt server-seitig erfasst, um die Login-Statistik im Dashboard darzustellen.

---

## [2.7.1] - 2026-06-07

### Fixed

**Gespeicherte Suchen wieder nutzbar (PLAN-031)**
- Suchen ließen sich nicht mehr speichern (Button ohne Reaktion) und die Liste gespeicherter Suchen war leer. Ursache: der Datenbank fehlten neun Filter-Spalten, sodass jeder Zugriff fehlschlug. Die Spalten werden jetzt automatisch ergänzt — gespeicherte Suchen funktionieren wieder, vorhandene Suchen waren nie verloren. Schlägt ein Laden künftig fehl, bleibt die bestehende Liste erhalten statt zu verschwinden.

**Entfernungsberechnung bei Postleitzahl ohne Ortsname (PLAN-030)**
- Inserate, deren Standort nur aus einer Postleitzahl ohne Ortsnamen besteht (z. B. die österreichische „2450"), wurden teils auf ein zufälliges Land im Ausland verortet und zeigten dadurch absurde Entfernungen (beobachtet: 16.230 km). Solche Inserate zeigen jetzt korrekt **keine** Entfernung statt einer falschen. Bereits gespeicherte Altinserate werden dadurch nicht rückwirkend korrigiert.

---

## [2.7.0] - 2026-05-31

### Added

**Eigener Admin-Bereich (PLAN-029)**
- Neue Subpage `/admin`, nur für Admins erreichbar: Die Admin-Funktionen (LLM-Verwaltung, Nutzer-Freischaltung) sind aus dem Profil dorthin umgezogen. Im Profil führt ein „Admin-Bereich"-Button in den neuen Bereich.
- In der Freischalt-Liste zeigt jede Nutzerzeile jetzt zusätzlich das „Zuletzt gesehen"-Datum an.

### Changed

- Die Admin-Karten (LLM-Verwaltung, Nutzer-Freischaltung) wurden aus dem Profil in den neuen Admin-Bereich verschoben.

---

## [2.6.0] - 2026-05-31

### Added

**Benutzer-Freischaltung im Profil (PLAN-028)**
- Neue Admin-Karte im Profil zum Freischalten neu registrierter Accounts: eine Liste aller Nutzer mit einem Approved-Schalter pro Zeile. Der eigene Account lässt sich nicht abschalten; beim Entziehen einer Freischaltung erscheint ein Bestätigungsdialog. Die Karte ist nur für Admins sichtbar.
- Pull-to-Refresh am Handy: die Freischalt-Liste durch Herunterziehen aktualisieren.

---

## [2.5.0] - 2026-05-31

### Added

**Web-Push-Benachrichtigungen (PLAN-027)**
- Benachrichtigungen kommen jetzt direkt im Browser bzw. in der installierten PWA an — pro Gerät einzeln aktivierbar.
- Auf dem Handy erscheint nach dem Login ein Banner zum Aktivieren der Benachrichtigungen.
- Im Profil verwaltest du deine registrierten Geräte (einzeln entfernbar) und schaltest Web-Push pro Account an/aus.
- Benachrichtigt werden weiterhin neue Treffer gespeicherter Suchen sowie Statusänderungen an Merklisten-Einträgen (verkauft / Preisänderung / gelöscht).

### Removed

- Telegram-Benachrichtigungen vollständig entfernt — Web Push ist der einzige Benachrichtigungskanal. Die Telegram-Verknüpfung im Profil entfällt.

### Breaking

- Telegram-Subsystem komplett entfernt: Routen `/api/telegram/*` gelöscht, Einstellungen `TELEGRAM_*` entfernt, DB-Tabelle `telegram_link_tokens` sowie die Spalten `users.telegram_chat_id`/`telegram_linked_at` gelöscht (idempotent, kein Datenmigrations-Code). `/api/auth/me` liefert die Telegram-Felder nicht mehr.
- Benachrichtigungs-Einstellungen werden jetzt über `GET/PUT /api/notifications/preferences` bedient (vorher `/api/telegram/prefs`).
- Neue Env-Variablen für Push-Versand erforderlich: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` (ohne diese ist Push deaktiviert, kein Crash). Fav-Sweep-Knöpfe umbenannt: `TELEGRAM_FAV_SWEEP_INTERVAL_MIN → FAV_SWEEP_INTERVAL_MIN`, `TELEGRAM_FAV_DELETED_DAYS → FAV_DELETED_DAYS`.

---

## [2.4.0] - 2026-04-28

### Fixed

**Saved Searches speichern jetzt alle Filter (PLAN-026)**
- Beim Speichern einer Suche werden Modelltyp, Subtyp, Preisspanne, Antrieb, Vollständigkeit, Versand-Toggle sowie die Ansicht-Toggles „Ältere anzeigen"/„Nur Verkaufte" mitpersistiert. Vorher gingen all diese Felder verloren — gespeichert wurden nur PLZ/Distanz/Sort/Suchbegriff/Kategorie.
- Beim Aktivieren einer gespeicherten Suche werden alle Felder als URL-Parameter wiederhergestellt; FilterPanel zeigt die ursprünglichen Werte.
- Drift-Detection (FAB „Aktualisieren") reagiert auf Änderungen aller Filter, nicht nur der fünf Kern-Felder.
- Filter-Summary-Chip in der Merkliste zeigt die zusätzlichen Filter (z. B. „Flugzeug, Jet, ab 100 €, Versand").

### Added

- Whitelist-Validierung für `model_type`/`model_subtype` und `ge=0`-Constraint für `price_min`/`price_max` in den Saved-Search-Schemata — verhindert stille Null-Treffer und 422-Fehler beim Re-Aktivieren.
- Helper-Modul `frontend/src/lib/savedSearchCriteria.ts` als zentrale Stelle für Filter↔SavedSearch-Konvertierung.

### Changed

- `writeFiltersToParams` ist jetzt eine reine Funktion (`URLSearchParams` returnen), kein Side-Effect-Setter mehr.
- `handleActivateSearch` nimmt direkt ein `SavedSearch`-Objekt entgegen statt eines partiellen `SearchCriteria`.

### Breaking

- `saved_searches`-Tabelle erweitert um 9 neue Spalten (`price_min`, `price_max`, `drive_type`, `completeness`, `shipping_available`, `model_type`, `model_subtype`, `show_outdated`, `only_sold`). Bestehende Reihen erhalten NULL — kein Datenverlust. Auf Prod manuelles `ALTER TABLE` nötig (siehe PLAN_026 Verification-Block), da das Projekt kein Alembic nutzt.

---

## [2.3.1] - 2026-04-19

### Added
- Version number displayed in profile card (below logout button)

## [2.3.0] - 2026-04-19

### Removed

**Preisbewertung (Median-System) entfernt (PLAN-025)**
- Badge „Günstig / Fair / Teuer" auf Listing-Karten entfernt
- Filter-Chip „Nur Günstige" entfernt (Mobile + Desktop)
- DB-Spalten `price_indicator`, `price_indicator_median`, `price_indicator_count` gelöscht
- Hintergrund-Job `recalculate_price_indicators` entfernt
- Telegram-Benachrichtigung „Preisbewertung geändert" + Preference `fav_indicator` entfernt
- `similarity.py` + Homogeneity-Bewertung entfernt — wurde nur vom Preis-Job gebraucht

### Changed

**Vergleichs-Popup („Ähnliche Inserate") vereinfacht**
- Nur noch auf der Detailseite aufrufbar, nicht mehr aus der Karten-Übersicht
- Harte Filter statt Similarity-Score: gleiche Kategorie + (falls am Inserat gesetzt) Modelltyp, Subtyp, Antrieb, Spannweite ±25 %
- Sold + Outdated Inserate werden jetzt mit angezeigt (Preisvergleich)
- Zeigt pro Treffer nur Titel + Preis + Link zur Original-Annonce
- Max. 30 Treffer, nach Datum absteigend sortiert
- Count wird beim Öffnen der Detailseite geladen und als Badge am Button angezeigt; Button ist disabled bei 0 Treffern

### Fixed

- Filter „Nur Verkaufte" und „Ältere anzeigen" wirken jetzt tatsächlich auf die Haupt-Liste. Der `useInfiniteListings`-Hook hat die beiden Flags aus der URL gelesen, aber nicht an die API weitergereicht — URL-Pill aktiv, aber Backend bekam den Default-Feed. Zusätzlich Filter-Dimensionen dedupliziert (`FilterDimensions` + `filterDimensionsEqual`), damit diese Drift-Klasse künftig typ-gesichert auffällt. Regressionstest deckt Pill → Netzwerkaufruf ab.

### Breaking

- `GET /api/listings?price_indicator=…` wird ignoriert (Param entfernt)
- `GET /api/listings/{id}/comparables` liefert neues Response-Schema (`count` + `listings[]` mit `id/title/url/price/price_numeric/posted_at`). Keine `match_quality`, `median`, `similarity_score` mehr.
- `ListingSummary` / `ListingDetail` haben `price_indicator*` nicht mehr

---

## [2.2.0] - 2026-04-19

### Added

**Filter-Toggles „Ältere anzeigen" und „Nur Verkaufte" (PLAN-024)**
- Beide Filter in Mobile-Sheet (FilterPanel) und Desktop-Dropdown (PlzBar) unter „Ansicht"
- „Ältere anzeigen" wird deaktiviert, sobald „Nur Verkaufte" aktiv ist
- URL-Parameter `show_outdated` und `only_sold` für teilbare Filter-Links
- ALT-Badge auf ListingCard für veraltete, nicht verkaufte Inserate

### Changed

**Phase 3: veraltete Inserate werden markiert statt gelöscht**
- Inserate älter als 8 Wochen erhalten `is_outdated = TRUE` statt DB-Delete → Historie bleibt erhalten
- Default-Feed (`GET /api/listings`) blendet verkaufte **und** veraltete Inserate aus; Favoriten bleiben unverändert vollständig sichtbar
- ScrapeLog zeigt „X veraltet" statt „X gelöscht" (Feld `ScrapeSummary.marked_outdated` ersetzt `deleted_stale`)

### Breaking

- `GET /api/listings` filtert jetzt Default `is_sold = FALSE AND is_outdated = FALSE` (vorher: alle). Opt-in via `show_outdated=true` bzw. `only_sold=true`.
- `ScrapeSummary.deleted_stale` → `marked_outdated` (Backend + Frontend)

---

## [2.1.1] - 2026-04-19

### Fixed

**Doppelte Suchleiste auf Desktop entfernt**
- v2.1.0 hatte im FilterPanel eine eigene Desktop-Filterleiste hinzugefügt, die parallel zur bestehenden PlzBar angezeigt wurde — zwei Suchfelder übereinander
- FilterPanel ist jetzt wieder mobile-only (Sticky-Suchleiste + Bottom-Sheet)
- PlzBar ist auf Desktop die einzige Suchleiste und wurde um die fehlenden Filter erweitert: Versand, Preis-Bewertung, Modelltyp, Subtyp — damit volle Filter-Parität Desktop ↔ Mobile
- Active-Filter-Badge im Desktop-Filter-Button berücksichtigt jetzt alle Filter

---

## [2.1.0] - 2026-04-18

### Added

**Desktop-Filterleiste mit Dropdown (FilterPanel)**
- Desktop-Ansicht zeigt jetzt eine dedizierte Filterleiste mit Suche, Entfernung und Sortierung direkt sichtbar
- Weitere Filter (Kategorie, Preis, Versand, Preis-Bewertung, Modelltyp, Subtyp) sind über ein Dropdown erreichbar
- Aktive Filter werden im Dropdown-Button durch einen lila Punkt signalisiert
- Klick außerhalb schließt das Dropdown automatisch

**Lifecycle-Timestamps für Inserate (PLAN-007)**
- Neue DB-Spalte `created_at`: Zeitpunkt der Ersterfassung eines Inserats (wird nie überschrieben)
- Neue DB-Spalte `sold_at`: Zeitpunkt, zu dem ein Inserat erstmals als verkauft erkannt wurde (NULL solange aktiv)
- Beide Spalten werden automatisch befüllt — rückwirkend für alle bestehenden Einträge via idempotenter Migration
- Ermöglicht DB-seitige Diagnose: wann wurde ein Inserat erstmals gesehen, wann als verkauft markiert

---

## [2.0.0] - 2026-04-18

### Added

**eBay.de als zweite Anzeigenquelle (PLAN-023)**
- Inserate von eBay.de werden alle 30 Minuten automatisch abgerufen (eBay Browse API)
- eBay-Inserate durchlaufen dieselbe LLM-Analyse und Preisindikator-Pipeline wie rc-network-Inserate
- Alle Listingkarten zeigen ein „eBay"-Badge wenn das Inserat von eBay stammt
- API: `GET /api/listings` akzeptiert neuen Filterparameter `source` (`rcnetwork` oder `ebay`)
- Neue DB-Spalte `source` in der `listings`-Tabelle (Standardwert: `rcnetwork`)
- Verkaufte eBay-Inserate werden stündlich erkannt (HTTP 404 = verkauft/entfernt)

---

## [1.9.0] - 2026-04-18

### Added

**Modelltyp- und Subtyp-Filter (PLAN-022)**
- Filtersheet (Mobile) zeigt zwei neue Dropdowns: Modelltyp (Flugzeug, Hubschrauber, Segler, Multicopter, Boot, Auto) und Subtyp (dynamisch je Typ)
- Subtyp-Dropdown ist deaktiviert solange kein Typ gewählt ist; bei Typwechsel wird Subtyp automatisch zurückgesetzt
- Modelltyp-Sektion wird ausgeblendet wenn die Kategorie den Typ bereits impliziert (rc-cars, Schiffsmodelle)
- Beide Filter werden in der URL persistiert und beim Seitenload wiederhergestellt
- Backend: `GET /api/listings` akzeptiert jetzt `model_type` als Filterparameter (war bisher nur `model_subtype`)

---

## [1.8.0] - 2026-04-18

### Changed

**LLM-Extraktor: kontrolliertes Vokabular für Modelltypen (PLAN-021)**
- `model_type` und `model_subtype` werden jetzt auf feste Erlaubt-Listen geclampt — unbekannte LLM-Werte landen automatisch als `null`
- LLM-Prompt listet exakte Subtypen je Kategorie auf statt offener Beispiele
- Bestandsdaten (3500+ Listings) einmalig normalisiert: `high-wing`/`highwing` → `hochdecker`, `3D` → `3d` etc.
- Suche durchsucht jetzt Titel, Hersteller, Modellname, Typ und Subtyp — nicht mehr Freitext-Beschreibung

---

## [1.7.0] - 2026-04-18

### Changed

**Preisvergleich: Similarity-Ranking statt starrer Gruppen (PLAN-020)**
- Comparables-Modal zeigt jetzt nach Ähnlichkeit sortierte Inserate statt einer fixen Typ-Gruppe
- Preisindikator (deal/fair/expensive) wird nur noch gesetzt wenn das Vergleichscluster homogen genug ist — bewusste Stille für heterogene Daten
- Pro Inserat wird die Ähnlichkeitsstufe angezeigt (sehr ähnlich / ähnlich / entfernt)
- Median-Anzeige im Modal erscheint nur bei homogenem Cluster, sonst ehrlicher leerer Zustand
- Preis-Indikator-Job läuft jetzt unabhängig von der LLM-Analyse alle 15 Minuten

---

## [1.6.0] - 2026-04-17

### Added

**Telegram-Benachrichtigungen (PLAN-019)**
- Jeder User kann seinen Telegram-Account im Profil verknüpfen (Deep-Link, ein Klick)
- Digest-Benachrichtigungen zu neuen Treffern gespeicherter Suchen — werden automatisch nach jedem Scrape-Lauf verschickt, via bestehende Notification-Plugin-Architektur
- Event-Benachrichtigungen bei Statusänderungen an Merklisten-Einträgen: verkauft / Preisänderung / gelöscht / Preisbewertung
- Per-User-Toggles im Profil für jede der 5 Benachrichtigungsarten
- Telegram-Subsystem ist komplett deaktiviert wenn `TELEGRAM_BOT_TOKEN` nicht gesetzt ist (Default)
- Blockierter Bot wird automatisch entknüpft (403-Auto-Unlink nur bei spezifischen Blocked-Fragmenten)
- Webhook-Security: Shared-Secret-Header-Prüfung, HTTPS-only Deeplink-Validierung im Client

---

## [1.5.0] - 2026-04-16

### Added

- Preisvergleich-Modal: Klick auf Price-Indicator-Badge öffnet eine sortierte Liste aller vergleichbaren Inserate mit Median-Marker, Zustand, Stadt und Preis
- Funktioniert als Desktop-Popover und mobiles Bottom-Sheet mit Swipe-to-Close
- Neuer Endpoint `GET /api/listings/{id}/comparables` mit zweistufiger Gruppierung (Modell → Typ-Fallback)

---

## [1.4.0] - 2026-04-15

### Added

**Dynamische LLM-Kaskade (PLAN-018)**
- Free-Tier-Modelle werden alle 12 Stunden automatisch von OpenRouter aktualisiert
- Pro Anfrage wird die Kaskade durchlaufen; ein Modell das 3 Mal in Folge scheitert wird für 1 Stunde automatisch deaktiviert
- Paid-Fallback `mistralai/mistral-nemo` via `.env` bleibt als letztes Sicherheitsnetz bestehen
- Admin-Panel im Profil (nur für Admin-Rolle) zeigt aktive Modelle, Aktiv-Status, Kontext-Länge, letzten Fehler und einen manuellen Refresh-Button
- Neue DB-Tabelle `llm_models` mit `is_active`, `disabled_until`, `consecutive_failures`, `last_error` und Timestamps
- Admin-Endpoints `GET /api/admin/llm-models` und `POST /api/admin/llm-models/refresh` (beide admin-only)
- Scheduler-Logging zeigt bei jedem Refresh: added / kept / removed Modelle

### Fixed

- Frontend: Listings-Seite behält beim Öffnen und Schließen des Detail-Modals Filter, Scroll-Position und Suchparameter bei
- Frontend: Kein infiniter Loop mehr beim Direkt-Öffnen von `/listings/:id` Cold-Links

### Changed

- Frontend: `window.confirm()` ersetzt durch Aurora-Glass-Confirmation-Dialog mit Focus-Trap, Escape/Enter und Scale-Animation

---

## [1.2.0] - 2026-04-14

### Added

**LLM-Analyse & Preisindikator (PLAN-014)**
- LLM-Hintergrundworker (alle 2 min, 3 Inserate/Lauf) mit OpenRouter: extrahiert Hersteller, Modell, Typ, Antrieb, Vollständigkeit, Versand-Verfügbarkeit
- Preiskorrektur: LLM-geparster Preis überschreibt `price_numeric` bei deutschen Zahlenformaten (z.B. "VB. 4.500 Euro")
- Preisindikator `deal` / `fair` / `expensive` — gespeichert in DB per SQL-Job (Median ±25%, min. 5 Vergleichsinserate)
- Filter-Chips in der Suche: "Versand möglich" und "Nur Schnäppchen"
- Neue API-Filter: `drive_type`, `completeness`, `model_subtype`, `shipping_available`, `price_indicator`
- Preisindikator-Badge (Schnäppchen/Marktüblich/Hoch) auf Detailseite
- `drive_type`, `completeness`, `shipping_available` in Listing-Karten sichtbar

### Changed
- LLM-Analyse: `analyzed_at`/`analysis_retries` (alter Ansatz) → `llm_analyzed` Boolean-Flag (einfacher, kein Retry-Counter)
- Preisindikator-Wert `"bargain"` → `"deal"` (konsistent mit SQL-Berechnung)
- Analyse-Interval von 2h auf 2min reduziert (3 Inserate pro Lauf, passend zum Free-Tier-Limit)

---

## [1.1.0] - 2026-04-14

### Added

**Benutzer-Merkliste (PLAN-015)**
- Jeder Benutzer hat jetzt seine eigene, unabhängige Merkliste (`user_favorites`-Tabelle mit FK auf `users` + `listings`)
- Bestehende Marco-Favoriten wurden via Email-Lookup migriert
- `is_favorite` und `favorited_at` aus `listings`-Tabelle entfernt

**LLM-Analyse Infrastruktur (Basis für PLAN-014)**
- `backend/app/analysis/` Modul: `extractor.py` (OpenRouter), `job.py` (Hintergrundworker), `backfill.py` (CLI)
- OpenRouter-Config: Primary `qwen/qwen3-30b-a3b:free`, Fallback `mistralai/mistral-nemo`
- `openai>=1.40` als Dependency
- DB-Felder für LLM-Daten: `manufacturer`, `model_name`, `model_type`, `model_subtype`, `drive_type`, `completeness`, `attributes`, `llm_analyzed`, `price_indicator`, `shipping_available`
- API-Schemas und Frontend-Types um Analyse-Felder erweitert

**Activity Tracking**
- `last_seen_at` auf `users` — wird bei jedem `/auth/me` aktualisiert
- Benutzeridentifizierung in Backend-Logs

### Fixed
- **OAuth 500**: Doppelter Callback (zweiter Request nach Button-Klick) führte zu `httpx.HTTPStatusError` vom Google-Token-Endpunkt → wird jetzt abgefangen und zu `/login?error=denied` weitergeleitet
- **OAuth 400**: Ungültiger State löst jetzt Redirect statt HTTP 400 aus
- **Login-Button**: Deaktiviert nach erstem Klick (verhindert Doppelklick-Fehler)
- **Preisparser**: `"VB. 4.500 Euro"` wurde fälschlicherweise als `0.45` geparst — führende Nicht-Ziffern werden jetzt korrekt entfernt
- `ScrapeSummary.deleted_sold` → `cleaned_sold` (korrekter Feldname des Orchestrators)

---

## [1.0.0] - 2026-04-13

### Added

**Auth & Roles**
- User role enum (`member` / `admin`) on the `users` table — default `member`
- "Als verkauft markieren" button on detail page visible to admins only
- Scrape-Log button in header visible to admins only
- Admin role auto-assigned via `init_db` migration for configured email

**Detail Page**
- Hero image (first image, full-width) above the content card
- Remaining images shown as a scrollable gallery below the description
- "Weitere von {author}" section at the bottom — 3-column grid on desktop, single column on mobile
- `GET /api/listings/by-author` endpoint for fetching listings by the same author

**Mobile UI**
- Sticky full-width search bar with PLZ status indicator (green location icon / red "!" badge)
- Filter bottom sheet modal with slide-up animation via `createPortal`, swipe-down to dismiss
- Backdrop tap to close filter modal
- X button removed from filter modal (replaced by swipe + backdrop tap)
- Mobile footer Merkliste badge replaced with a dot (count shown on Merkliste page instead)
- Unread badge on "Suchen" tab in FavoritesPage (fix: `markViewed` called only on unmount)
- Back button removed from Profile page (footer handles navigation)
- Spacing above "← Zurück zur Liste" button on detail page

**Desktop UI**
- Second sticky bar (PlzBar) with search, sort, filter popover, and person dropdown
- Filter popover: category, distance, price range
- Person dropdown: user avatar with initials, "Mein Standort" PLZ input, logout
- PLZ status indicator in search input (green chip / red "!") — opens person dropdown on click
- Merkliste button moved to main header with unread count badge

**Filters**
- Price range filter (`price_min` / `price_max`) on both desktop popover and mobile modal
- Backend validates `price_min <= price_max`, filters on `price_numeric` column

**Login Page**
- Slim footer with Datenschutzerklärung link
- Privacy policy modal (scrollable, closeable)

**PWA**
- Install prompt
- Homescreen icon

### Fixed
- Mobile search bar now truly sticky (removed `pt-4` top padding that caused pre-sticky scroll)
- Filter panel full-width on mobile via `-mx-3`
- Bottom sheet z-index issue resolved via `createPortal` (sticky parent created stacking context)
- Trash button on FavoriteCard aligned to card padding (`top-3` instead of `top-0`)
- Unread badge visible during Merkliste page visit (deferred `markViewed` to unmount)
- Input text color softened from pure white to `rgba(248,250,252,0.85)`

### Infrastructure
- CI deploys only on GitHub Release (not on every push to `main`)
- HSTS, security headers, health check on deploy
- Deploy splits into separate build and deploy jobs
