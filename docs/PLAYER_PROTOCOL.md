# Player protocol

How a player finds a server, pairs, and stays in sync. Every player (browser, Electron, Android,
Tizen, webOS, BrightSign) runs the same HTML5 player and speaks this protocol. All paths are under
`/api/v1`.

## Discovery (optional)

The player broadcasts the UDP datagram `SIGNMASTER_DISCOVER` to port 8089. Each server replies
to the sender with JSON:

```json
{ "product": "SIGNMASTER", "version": "1.0.0", "protocol": 1, "port": 8080, "scheme": "http" }
```

Turn this off with `SIGNMASTER_DISCOVERY_ENABLED=false`. Browsers can't send UDP, so only native
players offer **Find on network**. Before using a typed address, the player checks
`GET /api/v1/system/info` returns `"product": "SIGNMASTER"`.

## Pairing

1. `POST /pairing/request` with device details (`platform`, `device_uid`, `serial`, `model`, `os_version`, `app_version`,
   `resolution`, `capabilities`, optional `enrollment_key`). The response holds an 8-character
   `code` (letters and digits without look-alikes such as 0, O, 1 and I), a `pairing_id` and a
   `poll_secret`.
2. The player shows the code and polls `GET /pairing/{pairing_id}` with header
   `X-Pairing-Secret: <poll_secret>`.
3. An administrator enters the code in the dashboard (`POST /pairing/claim`).
4. The next poll returns the device `token`, once. The player stores it.

Codes expire after 15 minutes (`SIGNMASTER_PAIRING_CODE_TTL_MINUTES`) and claims are rate limited.
With a valid enrolment key the request is approved at once, with the key's site, groups and
settings.

## Authenticated device calls

Header: `Authorization: Device <token>`. The server stores only a SHA-256 hash of the token.

| Call | Purpose |
|---|---|
| `GET /device/time` | Server time and time zone, for clock skew correction |
| `GET /device/manifest` | Everything the player should play: schedules, playlists, layouts, assets with SHA-256, settings, fallback, emergency state. Supports `If-None-Match` and returns `304` when unchanged |
| `GET /device/media/{asset_id}` | Asset download with `Range` support; `ETag` and `X-Content-SHA256` headers. The player verifies the hash before using a file |
| `GET /device/datasources/{id}` | Cached data for widgets (feeds, weather, calendars, social, Salesforce…) |
| `POST /device/heartbeat` | Status every 30 s: current item, display state, storage, memory, dropped frames, errors, versions. The reply carries pending commands, active emergency messages and `conditions`: the current state of every condition (`{"3": true, "5": false}`) |
| `POST /device/events` | Proof-of-play and health events, batched, kept while offline |
| `POST /device/logs` | Diagnostics on request |
| `POST /device/screenshot` | JPEG screenshot in answer to a command |
| `POST /device/commands/{id}/ack` | Command result |
| `WS /device/ws` | Push channel: manifest changed, commands, emergency messages, condition changes (`{"type": "conditions", "states": {...}}`). Optional; the player falls back to heartbeat polling |

A schedule rule can carry `"condition": {"id": 3, "negate": false}`. It is active only while the
player's last known state for condition 3 is `true` (`false` with `negate`). A condition the player
has no state for keeps the rule inactive. Players store the last states they were sent, so
conditional schedules keep working offline with the last known values.

`GET /device/qr.svg?data=...` returns a QR code for the player to show (used for the guest sharing link).

**Guest screen sharing.** The manifest's `player.cast` is `null` or
`{"enabled": true, "show_code": bool, "code": "123456" | null, "until_ms": int | null, "airplay": bool}`
(`code` only when it should be shown on the screen). A guest's offer and network candidates arrive on
the push channel as `{"type": "cast_signal", "session": "...", "msg": {"type": "offer", "sdp": "..."}}`;
the player answers with `POST /device/cast/{session}/signal` and `{"msg": {...}}`, where `msg.type` is
`answer`, `candidate`, `playing`, `error` or `bye`. `{"type": "cast_end", "session": "..."}` means the
guest stopped or staff turned sharing off. Players should stop at `until_ms` by themselves.

Commands: `reboot`, `reload`, `screenshot`, `identify` (optional `payload.text` to show instead of the player's name), `clear_cache`, `collect_diagnostics`,
`update_app`, `sync_now`, `set_volume`, plus display power and audio output.

## Cross-origin access

Packaged players load from `file://`, `app://` or `https://appassets.androidplatform.net`, so the
device paths above (`/api/v1/device/`, `/api/v1/pairing/`, `/api/v1/system/info`) answer CORS
requests from any origin, without cookies. Allowed headers: `Authorization`, `Content-Type`,
`Range`, `If-None-Match`, `X-Pairing-Secret`. Dashboard paths stay same-origin only.

## Native bridge

A platform package can define `window.signmasterNative` before `player.js` loads (in
`signmaster-bridge.js`). Every method is optional; the player checks `capabilities()` and reports
it to the server, so the dashboard only offers what a player can do.

| Method | Returns |
|---|---|
| `platform` | `"electron"`, `"android"`, `"tizen"`, `"webos"`, `"brightsign"` |
| `deviceInfo()` | `{ device_uid, model, os_version, … }` |
| `capabilities()` | `{ display_power_control, reboot, screenshot, audio_output_control, … }` |
| `setDisplayPower(on)` | Promise of `"confirmed"`, `"requested"` or `"unsupported"` |
| `getDisplayPower()` | Promise of `"on"`, `"standby"` or `"unknown"` |
| `reboot()` | Promise |
| `screenshot()` | Promise of a `data:` JPEG URL or `null` |
| `storage()` | Promise of `{ total, free }` in bytes |
| `setAudioOutput(output)` | `output` is `auto`, `hdmi`, `analog`, `spdif`, `usb` or `none` |
| `setVolume(v)` | `v` from 0 to 1 |
| `discover(timeoutMs)` | Promise of server replies (see Discovery) |
| `peerShare(enabled, key)` | Start or stop serving the cache to other players at the site. Promise of `{ port, addresses }` or `null` |
| `airplay(enabled, name)` | Optional. Start or stop an AirPlay receiver under the screen's name (Electron on Linux, when UxPlay is installed). Promise of `true` if running |
| `peerFetch(url, key, start, end)` | Promise of `{ status, data }`: a byte range of a file from another player |
| `onPeerRead(handler)` | Registers `handler(sha256, start, end)`, which resolves to `{ size, data }` or `null`, for serving files |
| `serverUrl()`, `enrollmentKey()` | Provisioned values |

Packaged builds embed provisioning at the top of the bridge as
`window.SIGNMASTER_CONFIG = { "server": "…", "enrollment_key": "…" }` (written by
`platforms/package.mjs --server … --key …`).

## Site-local sharing

When a site has **Players here share downloads with each other** turned on, players that can serve
their cache (the Windows and Linux players) report `peer: { port, addresses, files }` in each
heartbeat, listing only their RFC 1918 LAN addresses. Each heartbeat reply then carries
`sharing: { enabled, key, peers: [{ id, name, urls, files }] }` with up to six online players at the
same site. The key is derived from the server's secret key and the site, so it differs by site.

A player downloading a deployment asks peers for each 4 MB chunk first:

```
GET http://192.168.1.20:8788/sm-peer/v1/blob/<sha256>
X-SM-Peer: <site key>
Range: bytes=0-4194303
```

Peers answer `206` with the bytes, `404` if they don't have the file, `403` for a wrong key and
`503` when busy (at most four requests at once). The player stops asking a peer that is unreachable
or refuses the key, checks every finished file against its SHA-256 as usual, and gets anything a
peer can't provide from the server. It reports the bytes it got from peers as
`download.peer_bytes`. Players without `peerFetch` download from the server as before.

## Offline behaviour

Media is stored in IndexedDB, keyed by SHA-256. The last manifest is kept and evaluated locally on
the player's clock (corrected by `/device/time`), so schedules, dayparts and fallback content
keep working with no server. Media and layout entries can carry `expires_ms` (epoch milliseconds):
from then on the player skips that item in playlists, treats schedules and fallback content for it
as inactive, and leaves expired media inside layouts empty, without waiting for a new manifest. `player.takeover` (`{"type", "id", "name", "until_ms"}`, or null) is "show
this now" content: until `until_ms` it plays in place of schedules, manual display states and
fallback content (emergency schedules and messages still win), and after that the player goes back
to the schedule by itself. Events queue locally and upload when the server is back. The service
worker that caches the player itself only runs in a secure context (HTTPS, `localhost`, `app://`,
Android asset loader); it isn't used from `file://`.
