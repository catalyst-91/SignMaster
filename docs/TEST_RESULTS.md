# Test results

Last full run: 10 December 2026, on Linux (Python 3.13, Node.js 22, Chromium from Playwright), from
a source checkout. Every number below comes from a run; nothing here was estimated.

| Suite | Command | Result |
|---|---|---|
| Server (pytest) | `cd server && python -m pytest -q` | **270 passed**, 0 failed |
| Server lint (unused or undefined names) | `ruff check --select F,E9 server` | 2 unused variables in tests, nothing else |
| Player unit tests | `cd player && npm test` | **44 passed**, 0 failed |
| Player type check | `cd player && npm run typecheck` | No errors |
| Dashboard unit tests | `cd web && npm test` | **7 passed**, 0 failed |
| Dashboard type check | `cd web && npx tsc --noEmit` | No errors |
| Electron native helpers, startup and updater | `cd platforms/electron && npm test` | **22 passed**, 0 failed (also on Windows in CI on every push) |
| Player end to end | `node e2e/player.e2e.mjs` | **9 of 9 checks passed** |
| Dashboard end to end | `node e2e/dashboard.e2e.mjs` | **27 of 27 checks passed** |
| Venue Event Mode end to end | `node e2e/venue.e2e.mjs` | **6 of 6 checks passed** |
| Fleet, kill switch and optional pages end to end | `node e2e/fleet.e2e.mjs` | **6 of 6 checks passed** |
| 1.2.1 additions end to end (call staff, swipes, ambient, beacon, queue, handoff, new pages) | `node e2e/extras.e2e.mjs` | **7 of 7 checks passed** |

## What the suites cover

**Server, 254 tests.** New in 1.2:

| File | Tests | Covers |
|---|---|---|
| `test_venue.py` | 14 | Venue Event Mode: bookings across midnight and daylight saving, display windows, arrows for every mounting and rotation, CSV import and export, display links, the feature hidden while off |
| `test_fleet.py` | 7 | Server profiles (one default, per site and per screen), on-screen settings reported and clamped, lock, PIN and pushes, launch on startup, audit entries |
| `test_rules.py` | 12 | Category separation including the loop wrap, share of voice within 3 points with repeats spread out, dependencies, reservation capacity, place-and-time rules, the sentence parser (times, days, dates, unknown words reported) |
| `test_roadmap.py` | 19 | Every optional feature off by default with its routes hidden and manifests unchanged; separation and share in real manifests; overbooking refused; sentence schedules only after confirming; place-and-time windows reaching the right screens only; the kill switch with no feature on; reliability settings and the startup spread; a spare taking over and handing back; outage grouping; the proof-of-play chain catching an edited play; anomaly, ROI, what-if and optimiser maths; audience counts only, simulated data labelled; one poll vote per browser; staff requests and the moderated photo wall; building events turning a condition; the Art-Net packet; layout checks; retention; per-screen language |

Earlier files:

| File | Tests | Covers |
|---|---|---|
| `test_ai.py` | 4 | Writing help: off without a key, key checked and stored encrypted and never returned, the request sent to Claude (model, structured output, fallbacks, box size, layout context), every mode, refusals and API errors, permissions and the per-person rate limit (the Anthropic client is replaced with a fake; no calls to Anthropic) |
| `test_auth.py` | 12 | First-run setup, login, lockout, sessions, roles, password rules |
| `test_backup.py` | 5 | Backup and verify, encrypted backups, tamper detection, restore, config export |
| `test_conditions.py` | 7 | Comparing numbers and text, picking values from data, weather conditions switching a schedule (manifest rule, heartbeat states, now playing), changes sent only when something changed, history, conditions in use can't be deleted, data conditions from pushed values, switches by private link and dashboard with auto-off, new links stopping old ones, viewers can't flip switches, sensor readings and missing readings, emergency schedules can't be conditional |
| `test_content_and_device.py` | 19 | Layouts, playlists, schedules, manifests, ETags, device API, media download with ranges |
| `test_datasources.py` | 5 | RSS and CSV parsing, Google Sheets links, validation, keeping the last good data when a refresh fails |
| `test_deployments.py` | 3 | Preflight checks, staged rollout and rollback, cancelling a rollout |
| `test_expiry.py` | 4 | Expiry times in manifests for media and layouts, expired content leaving manifests and playlists, saves without a date keeping it, the Coming down soon report (ending soon, expired but still used, waiting for approval), the daily summary lines, no digest when there's nothing to say, the Monday digest sent once to channels that want it |
| `test_integrations.py` | 5 | Recurring iCal events, Microsoft Graph, Salesforce and social media normalisers on recorded responses, secret masking |
| `test_mfa_sso.py` | 14 | RFC 6238 test vectors, clock drift and replay, recovery codes, two-step sign-in and attempt limits, secret encrypted at rest, turning off and admin reset, required-for-everyone policy, OpenID Connect sign-in against a fake provider (PKCE, state cookie, account linking and creation, email domains, rejecting wrong audience, issuer, expiry, nonce and signature) |
| `test_media.py` | 10 | Upload, de-duplication, thumbnails, resizing, video probing and transcoding, PDF and design import, versions, search, QR preview |
| `test_migrations.py` | 3 | Upgrade and downgrade on a fresh database, models match migrations, existing single sign-on accounts carried into the new linked-accounts table |
| `test_notify.py` | 8 | Channel validation and secret masking, Slack, Teams card, Twilio SMS and SMTP email payloads, failures logged rather than raised, offline after N minutes once per outage and back-online notices, site filtering, daily summary timing, disabled channels and permissions |
| `test_options_health_emergency.py` | 6 | Fallback, screensaver, health alerts, emergency broadcasts, new widget types, touch action validation |
| `test_pairing.py` | 7 | Pairing codes, claim, polling secret, enrolment keys, rate limits |
| `test_peers.py` | 2 | Site-local sharing: players at a sharing site learn which other players share and get the site key, players elsewhere get nothing, only LAN addresses and unprivileged ports are passed on, keys differ by site, turning sharing off |
| `test_phone.py` | 1 | Phone view summary: offline players, live emergency messages, switches, content waiting for approval, and what each role may do |
| `test_pos.py` | 5 | Square catalogue (categories, variations, per-location sold out and availability, pagination), Shopify GraphQL (inventory policy, store address validation), Lightspeed Retail (tax-inclusive prices, outlet stock, paging), POS data sources through the API with masked tokens |
| `test_previews.py` | 2 | Preview links: playing a layout without signing in (even before approval), only that layout's media served, feedback checked and stored, views counted, the link never shown again, stopping a link, expiry, permissions, deleted layouts stopping their links |
| `test_qr_links.py` | 1 | QR codes that count scans: only web addresses accepted, short link redirects, repeat opens counted once, daily counts and totals, changing the address, turning a link off, viewers can see but not change |
| `test_recommend.py` | 9 | Template library validity (243 templates), recommendations, reasons that don't repeat the chosen filters, text size rule, design check, contrast, QR tool, device CORS |
| `test_schedule_engine.py` | 11 | Priorities, dayparts, overnight windows, holidays, time zones, conditional schedules |
| `test_search.py` | 1 | Quick search: screens, layouts, playlists, media and schedules found by name with links to open them, deleted items hidden, signed-out requests refused |
| `test_secrets.py` | 5 | Credentials encrypted at rest (AES-256-GCM), key file permissions, wrong-key handling, migration of existing rows |
| `test_security.py` | 7 | Argon2id, pairing code alphabet and normalisation, password policy, roles, client address behind trusted proxies |
| `test_show_now.py` | 2 | Show something now: the takeover in the manifest and now playing, beating the schedule, other screens unaffected, back to the schedule when time is up, stopping early, finished takeovers tidied, checks on screens, length and content |
| `test_token_renewal.py` | 5 | Instagram and LinkedIn token renewal timing, retries and error reporting (recorded responses) |
| `test_whats_new.py` | 3 | What's new: the shipped changelog matches docs, unseen releases picked by version (several at once, none when up to date, the running version for people with nothing recorded, local build suffixes), the pop-up data for admins and others, new accounts not shown their starting version, marking it seen |
| `test_cast.py` | 3 | Guest screen sharing: turning it on (code, end time, what reaches the player), a guest joining with the code, the setup messages passed both ways and only the allowed kinds, one guest at a time, a wrong code refused, staff turning it off ending the session, sharing ending by itself at its end time, viewers not allowed to turn it on, changing options without moving the end time, a new code, and the player's own QR code needing its device key |
| `test_passkeys.py` | 3 | Passkeys with a software authenticator: adding one (resident key and user verification asked for), the same one refused twice, signing in without a username, a replayed answer and another site's answer refused, rename and remove, a passkey without user verification refused, other people's passkeys hidden and untouchable, deactivated accounts refused, the code step skipped and the two-factor policy satisfied |
| `test_sso_providers.py` | 6 | Several sign-in providers: add, edit (masked secrets kept), remove, secrets and keys never returned; Sign in with Apple end to end against a stand-in Apple (form post, no PKCE, `SameSite=None; Secure` cookie, the ES256 client secret checked with the team's public key, the name from Apple's first-sign-in form); one person signing in with two providers and still found after their email changes; a reply swapped onto another provider's sign-in refused; the old single-provider setting carried over; `email_verified` sent as text |
| `test_walls.py` | 3 | Screen walls: each player's tile, orientation and sync group in its manifest, the wall's player group, wall-sized layout with screen guides, screen numbers sent to each player, removing a screen and deleting the wall clear the settings, positions outside the wall, a player used twice or already in another wall |
| `test_trash.py` | 2 | Recently deleted: deleted playlists and media leave lists and screens but schedules stay, restoring brings everything back, editors can restore but only admins delete for good, the 30-day clean-up, shared media files kept until the last copy goes |
| `test_updates.py` | 18 | Release check, SHA-256 verified downloads, refusing releases without checksums, Windows scheduled-task install, Ubuntu updater switch-over and rollback (code and database), player update commands, update window, the Updates API |

**Player, 41 tests.** New: local display settings and geometry for every orientation, failover between servers and back, blocked windows on the player clock, pixel shift, startup stagger, the dead-man's switch, quarantine rollback. Earlier: fallback and screensaver choice, quote rotation, shared schedule test
vectors (also run by the server, so both sides agree, including conditional schedules and Show something now), Brisbane local time, sync position,
SHA-256 against Node's crypto, widget rendering, menu prices matched from a till, content expiry.

**Dashboard, 5 tests:** QR code payloads for links, Wi-Fi, contacts, email, phone and SMS.

**Electron, 22 tests:** launch on startup (the Linux autostart entry, the Windows and macOS login item, the saved choice), the optional AirPlay receiver (offered only on Linux with UxPlay installed; started once, restarted under a new name, stopped when turned off, with a stand-in for UxPlay), audio output selection, the macOS hardware ID, sharing downloads (only LAN addresses offered; the peer server answers only with the site key, in ranges, refuses unknown files and paths, and follows a key change), and the self-updater: which installs can update,
checksum verification, the silent Windows installer, AppImage replacement and relaunch, and
leaving the installed copy alone when a download is tampered with, and the macOS updater (which copies can update, unpacking beside the app, refusing to update from the disk image or an unwritable folder, and the swap script run for real with stand-in `open` and `xattr`).

**Dashboard end to end, 27 checks** (a real server and Chromium): first-run setup, every page
opens without errors, sign out and in, pairing a screen, media upload, template to Studio,
scheduling to a screen, an emergency message reaching the screen and clearing, the QR tool, the
Updates tab, a saved integration secret never reaching the browser, adding an email alert channel (and the test explaining that no email server is set up), giving a layout an end date in the Studio and seeing it under Coming down soon, adding a switch condition (its private link shown once and working without signing in), setting up a screen wall and opening its wall-sized layout with screen guides in the Studio, turning on two-factor sign-in then signing in with a code, adding a passkey in Settings and signing in with it with no password or code (using Chromium's virtual authenticator in place of Touch ID or Windows Hello), adding Google and Apple sign-in providers (the Apple key file read in the browser) and seeing their buttons on the sign-in page, writing help (off without a key, then suggestions put into a text box; the two writing-help requests are answered by the test because Anthropic isn't reachable from it), Show something now taking over a screen and handing back to the schedule, guest screen sharing turned on from the Players page (the code shown on the screen, the guest page opening signed out with the code filled in) and off again, deleting a playlist and restoring it from Recently deleted, quick search with Ctrl+K opening a screen and a page, a preview link opened signed out in a separate browser with feedback appearing back in the Studio, a QR code that counts scans (short link made, one real scan followed, counted and shown per day), the pop-up after signing in (what's new and an update waiting, with the server's answer supplied by the test; closing it marks it seen), and the phone view on an emulated iPhone 13 (signing in, the home-screen manifest, sending an emergency message that reaches the screen, and clearing it).

**Not tested here:** automatic updates against a real published release (none exists yet), the
Windows installer path on Windows, the Ubuntu updater on a real Ubuntu host with systemd, and
Android self-update on a device. Sharing downloads between two real players on a LAN is also untested: the server side, the peer server and the peer fetch are tested separately, but not two Electron players together. Writing help has not been run against the real Anthropic API (no key here). Passkeys have only been tried with Chromium's virtual authenticator, not with a real phone, Touch ID, Windows Hello or a security key. Sign in with Apple, Google and Microsoft have only been tried against stand-ins for their servers, not the real services. Guest screen sharing has only been tried between two Chromium browsers on one machine: not from a real laptop over Wi-Fi, not with Safari or Firefox as the guest, and not on Samsung, LG or BrightSign players. AirPlay through UxPlay has not been tried with a real Apple device or with UxPlay itself. The phone view has been checked in emulated phone browsers only, not on a physical phone or as an installed home-screen app. The logic is covered by the tests above with simulated releases.

**Electron, 4 tests:** PulseAudio sink parsing and choice, storage, LAN discovery against a local
responder.

**End to end, 9 checks** with a real server process and two Chromium players: 8-character pairing
codes; each player plays its own scheduled content; heartbeats report status; blackout of one
player only; proof-of-play delivery; playback continues with the server stopped and after a page
reload; players reconnect and pick up new content; a guest shares a screen to a player over WebRTC
(the code and QR code on the screen, the guest page joining, the video playing on the player, staff
turning it off) and a wrong code refused. Headless Chromium has no screen picker, so the guest's
"screen" there is a moving canvas; everything after the picker is the real path.

## Also checked by hand

- The packaged webOS player, loaded from `file://` in Chromium, paired with a running server and
  played content with no console errors.
- Electron discovery answered by the real server's discovery responder.
- Every template's text fits its box with the bundled fonts in Chromium (`node tools/fit_template_text.mjs --check`, 1008 text elements in 243 templates).
- In Chromium: an empty countdown shows 00:00:00, now/next labels on accent panels use the panel's text colour, and oversized text shrinks to fit its box.
- The server wheel contains the built dashboard, player, fonts, 243 templates and migrations.
- Dashboard pages reviewed in Chromium at 1440×900 in dark and light themes (README screenshots).

## Not tested

- Any physical signage hardware: Samsung, LG, BrightSign, Android devices, Raspberry Pi, or a real
  screen mounted upside down. Orientation is checked in Chromium screenshots.
- Lighting, people counters, beacons and building systems: only the simulated drivers and the
  Art-Net packet format are tested.
- Beacon scanners: sightings are only simulated or posted by the tests; no Bluetooth scanner was used.
- Voice control: the phrase matching is unit-tested, but speech recognition with a real microphone
  was not tried (headless Chromium has none). Swipes were tested with mouse gestures in Chromium,
  not on a touch screen. See [HARDWARE_DRIVERS.md](HARDWARE_DRIVERS.md).
- Launch on startup on a real Windows, Mac or Android device (unit-tested; the Android part is
  compiled in CI only).
- Failover between two servers sharing a PostgreSQL database. The e2e check uses two server
  processes sharing one SQLite data folder on one machine.
- The Windows installer and Ubuntu install script on clean machines outside CI.
- Integrations against live third-party services (only recorded responses).
