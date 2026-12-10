# API reference

## Where to find the full reference

Every server serves the full, current reference for its own version:

- **Interactive:** `https://<your server>/api/docs` (Swagger UI: try requests from the browser
  while signed in).
- **Machine-readable:** `https://<your server>/api/v1/openapi.json` (OpenAPI 3; generate a client
  from it).

This page covers how to authenticate, the rules every endpoint follows, and the endpoints added in
1.2. The players' own protocol is in [PLAYER_PROTOCOL.md](PLAYER_PROTOCOL.md).

## Authentication

| Who | How |
|---|---|
| People (dashboard) | Session cookie from `POST /api/v1/auth/login`. A session token can also be sent as `Authorization: Bearer <token>`. |
| Scripts and other systems | An API key from **Integrations → API keys**, sent as `Authorization: Bearer smk_...`. A key has the role it was given. |
| Players | The device token from pairing, sent as `Authorization: Device <token>`. Only `/api/v1/device/*` accepts it. |
| Public pages | A link token in the address (poll, photo wall, remote hands, preview links, condition switches). Each link does one thing and can be replaced to stop the old one. |

## Rules every endpoint follows

- **Request bodies:** JSON, unless an endpoint takes a file upload (`multipart/form-data`).
- **Errors:** `{"detail": ...}` with the usual status codes:
  - `401` not signed in;
  - `403` no permission;
  - `404` not found, or **the feature is turned off**;
  - `409` conflict;
  - `422` invalid input.
- **Optional features:** endpoints belonging to an optional feature answer `404` while that feature
  is off (**Settings → Advanced**, or `PUT /api/v1/system/features/{name}`). With the feature off,
  they behave exactly as if they didn't exist.
- **Audit log:** changes are written to it (`GET /api/v1/audit`).
- **Webhooks:** events are also sent to your webhooks (**Integrations → Webhooks**).

## Features

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/system/features` | List the optional features and whether each is on |
| PUT | `/api/v1/system/features/{name}` | `{"enabled": true}` turns one on (admins) |

Names: `venue_mode`, `ad_rules`, `optimiser`, `audience`, `interactive`, `venue_systems`,
`reliability`, `insights`, `staff`, `languages`, `compliance`.

## Fleet: server profiles, on-screen settings, startup

| Method | Path | What it does |
|---|---|---|
| GET / POST | `/api/v1/system/server-profiles` | List or add primary/secondary server pairs |
| PUT / DELETE | `/api/v1/system/server-profiles/{id}` | Change or remove one. Only one profile is the default. |
| GET | `/api/v1/players/{id}/local` | What the screen set on itself, whether it's locked, its PIN status |
| PUT | `/api/v1/players/{id}/local` | `{"locked": bool, "pin": "1234", "reset_pin": bool, "push": {...}, "clear_push": bool}`. A push applies even to a locked screen. |

## Kill switch (always available)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/kill-switch` | `{"scope": "players" \| "sites" \| "groups" \| "all", "target_ids": [...], "reason": "...", "minutes": 30}` blanks screens now. Needs display control. Returns `{"id", "clear"}`. |
| POST | `/api/v1/broadcasts/{id}/clear` | Ends it, like any emergency message |

## Advertiser rules (`ad_rules`)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/rules/meta` | Advertiser, category, share, `after` and `requires` for every item that has any |
| PUT | `/api/v1/rules/meta/{media:ID \| layout:ID}` | Set them for one item |
| GET | `/api/v1/rules/playlists/{id}` | The loop as screens will play it, achieved shares, warnings |
| GET / POST | `/api/v1/rules/reservations` | List or book airtime. `409` with the clashing days when a screen would go over 100%. |
| PUT | `/api/v1/rules/reservations/{id}` | Change a booking (status `held`, `confirmed` or `cancelled`) |
| GET | `/api/v1/rules/availability?player_id=&start=&end=` | Booked and free share per day |
| POST | `/api/v1/rules/parse` | `{"text": "..."}` returns a proposal. Nothing is saved. |
| POST | `/api/v1/rules/parse/confirm` | `{"proposal": {...}, "name": "optional"}` creates the schedule |
| GET / PUT | `/api/v1/rules/dayparts` | Named parts of the day used by the parser (`"lunch": ["11:00", "14:30"]`) |

## Content rules (`compliance`)

| Method | Path | What it does |
|---|---|---|
| GET / PUT | `/api/v1/compliance/rules` | Rules: `[{"flags": ["alcohol"], "site_tags": ["near_school"], "hours": ["07:00", "17:00"], "days": "12345", "reason": "..."}]`. Days run 1 = Monday to 7 = Sunday. Admins only. |
| PUT | `/api/v1/compliance/meta/{key}` | `{"flags": [...], "provenance": {"source", "creator", "licence", "generated_by", "ai_generated", "notes"}}` |
| GET | `/api/v1/compliance/checks?layout_id=&safe_pct=5` | Contrast, text size, safe area and flashing findings per layout |
| GET | `/api/v1/compliance/provenance` | Every media file with fingerprint, uploader and recorded source |

## Reliability (`reliability`)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/reliability` | Settings, spares and what they cover, recent rollbacks, each player's startup delay |
| PUT | `/api/v1/reliability` | Any of `stagger_s`, `pixel_shift`, `deadman_hours`, `quarantine`, `spare_after_min`, `group_outage_min` |
| POST | `/api/v1/players/{id}/hands-link` | A one-time link for someone on site |

## Insights (`insights`, `optimiser`)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/insights/proof/seal?until=YYYY-MM-DD` | Seal finished days now (also done hourly) |
| GET | `/api/v1/insights/proof/verify` | `{"ok": true, "days", "records", "head"}`, or the first day that was changed |
| GET | `/api/v1/insights/proof/receipt/{event_id}` | A receipt proving one play is in the sealed day, with `"valid"` |
| GET | `/api/v1/insights/anomalies?metric=plays\|scans\|audience&days=60` | The daily series with unusual days marked |
| POST | `/api/v1/insights/roi` | Cost of ownership, return, payback |
| POST | `/api/v1/insights/what-if?player_id=&on=` | `{"Advertiser": 50}`: the booked share on a day if that changed |
| POST | `/api/v1/insights/outcomes` | `{"key": "media:12", "count": 3}` records results credited to content (`optimiser`) |
| GET | `/api/v1/insights/optimiser/{playlist_id}?days=28&floor=5&cap=60` | Suggested shares (`optimiser`) |

## Audience counts (`audience`)

| Method | Path | What it does |
|---|---|---|
| POST | `/api/v1/device/audience` | Device token (`Authorization: Device <token>`). `{"people", "near", "dwell_s"}`; other fields are ignored. |
| POST | `/api/v1/audience/simulate?player_id=&hours=24` | Adds simulated counts, labelled as simulated |
| GET | `/api/v1/audience/summary?player_id=&days=7` | Totals, by hour (UTC), average dwell, whether the data is simulated |

## Polls (`interactive`)

| Method | Path | What it does |
|---|---|---|
| GET / POST | `/api/v1/polls` | List or start polls (`{"question", "options": [2 to 8]}`) |
| POST | `/api/v1/polls/{id}/close` | Stop voting |
| GET | `/p/{token}` | Public voting page (one vote per browser, changeable) |
| GET | `/p/{token}/results.json` | Public live results |

## Requests and photo wall (`staff`)

| Method | Path | What it does |
|---|---|---|
| GET / POST | `/api/v1/requests` | Staff requests. Approvers see everyone's; others see their own. |
| PUT | `/api/v1/requests/{id}` | `{"status": "approved" \| "rejected" \| "done", "note"}`. Approving a photo approves its media. |
| POST | `/api/v1/sites/{id}/photo-wall-link` | A new public upload link for the site; the old one stops working |
| GET / POST | `/share/{token}` | Public photo upload page (JPEG or PNG). Uploads wait for approval. |

## Lighting and building systems (`venue_systems`)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/drivers` | Drivers and whether each is simulated |
| POST | `/api/v1/venue-systems/cue` | `{"driver": "SimDmx" \| "ArtNetDmx", "host", "universe", "channels": {"1": 255}}`. Art-Net needs an admin. |
| POST | `/api/v1/venue-systems/building-event` | `{"event": "lift_out_of_service", "where": "Lift 2"}` turns the mapped condition on or off |
| PUT | `/api/v1/venue-systems/building-map` | `{"lift_out_of_service": {"condition_id": 4, "state": true}}` |

See [HARDWARE_DRIVERS.md](HARDWARE_DRIVERS.md) for what is simulated.

## Venue Event Mode (`venue_mode`)

Rooms, levels, bookings, wayfinding locations and routes, backgrounds, CSV import and export, and
revocable display pages, under `/api/v1/venue/*`. See `/api/docs`, tag **venue event mode**.

## Phone handoff (`interactive`)

| Method | Path | What it does |
|---|---|---|
| GET / PUT | `/api/v1/handoff/players/{id}` | The screen's handoff link, scan counts and its own `{title, text, url}` |
| POST | `/api/v1/handoff/players/{id}/new-link` | A new link; old codes stop working |
| GET / PUT | `/api/v1/handoff/content/{media:id \| layout:id}` | `{title, text, url}` shown while that content is on screen. Links must be http(s). |
| GET | `/h/{token}` | Public phone page. A QR element with data `{handoff}` encodes this link in manifests. |

## Queues and call staff (`queues`)

| Method | Path | What it does |
|---|---|---|
| GET / POST | `/api/v1/queues` | Queues; each has a push data source with `{name, open, serving, waiting, next, recent}` |
| PUT / DELETE | `/api/v1/queues/{id}` | Rename, prefix, site, open or closed |
| POST | `/api/v1/queues/{id}/next` | Call the next number |
| POST | `/api/v1/queues/{id}/reset` | Start again from 1 |
| GET / POST | `/queue/{token}` | Public phone page: take a number (one per phone, by cookie) |
| POST | `/queue/{token}/leave` | Leave the queue |
| GET | `/queue/{token}/state.json` | The queue's current numbers |
| POST | `/api/v1/device/call-staff` | Device token. `{"source": "touch" \| "voice" \| "phone", "note"}`. Repeats within a minute return the same call. Sends the `call_staff` alert. |
| GET | `/api/v1/staff-calls?open_only=true` | Calls waiting |
| POST | `/api/v1/staff-calls/{id}/done` | Mark as helped |

The touch action `{"do": "call_staff"}` is accepted in layout elements' `actions`.

## Voice and gesture control (`controls`)

No endpoints. Player option `controls: {gestures, voice, lang}` reaches the manifest as
`player.controls`.

## Digital twin (`twin`)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/twin/sites/{id}` | Plan and screens with `x`, `y` (metres east and north), `facing_deg`, online, what's showing |
| PUT | `/api/v1/twin/sites/{id}/plan` | `{"media_id", "width_m", "height_m"}` |
| PUT | `/api/v1/twin/players/{id}` | `{"x", "y", "facing_deg", "floor"}` (the wayfinding position) |

## Alert routing (`alert_routing`)

| Method | Path | What it does |
|---|---|---|
| GET / PUT | `/api/v1/alert-routes` | `{"routes": [{"name", "events": ["player_offline", "health", "emergency", "deployment_failed", "call_staff"], "site_ids", "hours": ["22:00", "06:00"], "days": "67", "channel_ids"}]}` |
| POST | `/api/v1/alert-routes/test` | `{"event", "site_id"}`: which channels would hear now. Nothing is sent. |

## Configuration history (`history`)

| Method | Path | What it does |
|---|---|---|
| GET | `/api/v1/history` | Latest versions of anything |
| GET | `/api/v1/history/{playlist\|layout\|schedule\|player\|settings}/{id}` | Versions of one item (`settings/server` for server settings) |
| GET | `/api/v1/history/versions/{id}` | One version with its saved data |
| GET | `/api/v1/history/diff?a={id}&b={id}` | Field changes from a to b, or to now without b |
| POST | `/api/v1/history/versions/{id}/restore` | Save that version again through the normal save. Needs the permission that save needs. |

## Themes and ambient mode (`ambient`)

| Method | Path | What it does |
|---|---|---|
| GET / PUT | `/api/v1/theme` | `{"colours": {"primary": "#1f4fd1", ...}}`; names: primary, secondary, accent, background, text, muted |
| PUT | `/api/v1/theme/sites/{id}` | A site's own colours (`{}` to follow the main theme) |
| GET / PUT | `/api/v1/ambient` | `{"enabled", "hours", "days", "condition_id", "content": {"type", "id"}, "dim": 0.1-1}` |
| PUT | `/api/v1/ambient/players/{id}` | A screen's own ambient settings (`{}` to follow the server's) |

Layout style values such as `"theme:primary"` are replaced with the colour in manifests, whether the
feature is on or not.

## Beacons (`beacons`)

| Method | Path | What it does |
|---|---|---|
| GET / PUT | `/api/v1/beacons/rules` | `{"rules": [{"name", "beacon_id", "min_rssi", "content": {"type", "id"}, "minutes", "cooldown_min", "player_ids"}]}` |
| POST | `/api/v1/device/beacons` | Device token. `{"beacons": [{"id", "rssi"}]}` from the screen's own scanner |
| POST | `/api/v1/beacons/sighting` | API key. `{"player_id", "beacons": [...]}` from a separate scanner |
| POST | `/api/v1/beacons/simulate` | The same, labelled simulated, for trying rules |
