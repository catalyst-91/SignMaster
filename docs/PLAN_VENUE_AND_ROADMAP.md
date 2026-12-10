# Plan: Venue Event Mode and platform roadmap

Written before the work began, and updated as it goes. Each line says what was already in
SIGNMASTER, what is added, and where it lives.

## What already exists (Step 0 findings)

| Area | Where | Notes |
|---|---|---|
| Data model | `server/signmaster/models.py` | Organizations, Sites (time zone, `options` JSON with wayfinding destinations), Players (orientation, resolution override, `options` JSON), Playlists, Layouts, Schedules (+ conditions, priority, campaigns, holidays), Media with approval, Walls, Alerts, Emergency broadcasts, Provisioning profiles, QR links |
| Settings | `get_setting`/`set_setting` (key-value `settings` table), `api/system.py` | There is no separate feature-flag system. The plan adds `features.py`: on/off flags kept in settings and shown under **Settings > Advanced** |
| Scheduling engine | `schedule_engine.py` (server) and `player/src/schedule.ts` (player) | The player resolves schedules locally from the cached manifest. This is the existing offline-first engine. Time zones use IANA zones, so daylight saving is already handled |
| Player runtime | `player/src/main.ts`, IndexedDB store, service worker, peer sharing | Content and the manifest are cached. Playback continues offline |
| Permissions | `security.py` (admin/editor/viewer + permissions), `UserSiteAccess` | Site-scoped access already exists. Zone and content-type scopes are added on top |
| Audit | `audit.py`, `AuditLog` | Every write is audited. Config history builds on this |
| Approval | `approval_status` on playlists, layouts and media | `require_approval` setting |
| Proof of play | `PlaybackEvent` (deduplicated uploads from players) | A hash chain is added to make it tamper-evident |
| Alerts | `notify.py` channels (email, Teams, Slack, SMS) | Severity, site, quiet hours and grouping are added |
| Provisioning | enrolment keys + `ProvisioningProfile` | Zero-touch is mostly there. Network discovery and `player.json` exist |
| Wayfinding | `wayfinding.py`, `SiteWayfinding.tsx` | Compass-based arrows per screen. Venue Event Mode adds booking-driven routes |
| Rotation | Player `applyDisplayGeometry` | Four orientations. The pairing and setup screens were not rotated (fixed here). There was no local override |
| Autostart | Electron `setLoginItemSettings` (Windows and macOS), Android `BOOT_COMPLETED` | Not configurable and not on Linux. Made configurable, with Linux added |
| Server failover | none | The player knew one server. Server profiles with primary and secondary are added |
| Webhooks and API keys | `webhooks.py`, `ApiKey` | Booking events are added |
| Retail | `pos.py` (Square, Lightspeed, Shopify price sync) | Low-stock alerts are added |
| AI | `ai.py` (writing help) | Generated variants and the plain-language schedule parser are added |
| Emergency and takeover | `emergency.py`, `Player.takeover` | Always win over every new mode |

## Order of work

1. **Phase 1: Venue Event Mode** (`venue.py`, `api/venue.py`, migration 0017, player `venue.ts`, web `pages/Venue.tsx`). Off by default behind the `venue_mode` flag.
2. **Foundations:** feature flags. Local player settings (orientation, sizing, safe area, scale, test pattern, PIN). Server profiles with failover. Launch on startup.
3. **Reliability:** dead-man's switch, black-start stagger, quarantine, pixel shift, hot-swap spare, config history, alert routing, remote hands.
4. **Scheduling:** separation and share of voice, takeovers, reservations, dependencies, plain-language parser, dayparting, optimisation, localisation, ambient mode, themes.
5. **Interaction, analytics, governance:** a driver interface with simulated drivers for sensors, DMX and beacons; content checks; compliance rules; provenance; kill switch; retention; proof-of-play chain; ROI.

## Defaults chosen (no input needed)

- Venue Event Mode scope is **organization-wide** (one setting), because the platform has a single tenant per server. Rooms belong to a Site, so the mode applies per venue through Sites.
- Booking times are stored as local date + `HH:MM` in the site's time zone and converted with `zoneinfo`. Midnight crossings are allowed (an end at or before the start means the next day).
- Arrow directions are stored relative to the physical mounting. The player rotates the arrow by the local orientation.
- The local setup PIN defaults to the last 4 characters of the player's pairing ID until set.
- Hardware features (camera counts, proximity, beacons, DMX/Art-Net, directional audio) get a driver interface and a **simulated driver**. Real hardware is untested and documented as such.

## Status (10 December 2026, release 1.2.0)

| Part | Status |
|---|---|
| Venue Event Mode | Done: server, player, dashboard, standalone display pages, CSV import and export. 14 server tests, 6 e2e checks. |
| Foundations | Done: feature flags; on-screen setup with PIN, lock and push; server profiles with failover and return; launch on startup. 7 server tests, 8 player tests, 4 Electron tests, 4 e2e checks. |
| Reliability | Done: dead-man's switch, startup stagger, quarantine rollback, pixel shift, hot-swap spare, grouped outage alerts, remote hands link, kill switch. |
| Scheduling | Done: separation, share of voice, reservations, dependencies, sentence parser with confirmation, dayparts, optimiser suggestions, per-screen language. |
| Interaction, analytics, governance | Done: driver interface with simulated drivers (people, DMX, building, beacon) and a real Art-Net sender; content checks; place-and-time rules; provenance; retention; proof-of-play chain; anomalies; ROI and what-if; polls; staff requests; moderated photo wall. |
| Built in 1.2.1 | Phone handoff, tap-to-queue and call-staff, voice and gesture control, a digital twin view, per-alert routing rules, config history with diff and restore, ambient mode and themes, beacon-triggered content. Each behind its own switch; 16 server tests, 3 player tests, 2 dashboard tests, 7 e2e checks. Beacon scanners and voice on real devices are not tested. |

## Items needing your input

- Physical hardware to validate the drivers, upside-down screens on real devices, and two servers on
  a shared PostgreSQL database.
