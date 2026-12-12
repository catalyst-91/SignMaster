# Architecture

```
                 ┌──────────────────────── Signmaster server ────────────────────────┐
 Browser ──────▶ │  Dashboard (React, /)          API (FastAPI, /api/v1)             │
 (admins)        │                                 ├─ auth, users, audit             │
                 │  Player files (/player)         ├─ media + ffmpeg/poppler jobs    │
                 │                                 ├─ layouts, templates, playlists  │
                 │  Discovery (UDP 8089)           ├─ schedules → manifests          │
                 │                                 ├─ deployments, approvals         │
                 │  Background jobs:               ├─ emergency broadcasts           │
                 │   data source refresh,          ├─ data sources (feeds, Graph…)   │
                 │   health checks, backups,       └─ device API + WebSocket push    │
                 │   media processing                                                │
                 │                    SQLite or PostgreSQL · media folder            │
                 └───────────────────────────────────────▲───────────────────────────┘
                                                         │ HTTPS/HTTP + WebSocket
         ┌──────────────┬──────────────┬─────────────────┼──────────┬──────────────┐
      Browser       Electron        Android         Tizen       webOS       BrightSign
                (Windows/Linux)    (WebView)       (.wgt)      (app)        (SD card)
         └──────────── same HTML5 player + small native bridge per platform ────────┘
```

## Server (`server/signmaster`)

- **FastAPI** application (`main.py`) serving the API, the built dashboard (`static/web`) and the
  built player (`static/player`). Runs under uvicorn; the Windows service wraps the same process
  with WinSW.
- **SQLAlchemy 2** models (`models.py`) with **Alembic** migrations (`migrations/`). SQLite by
  default (WAL mode), PostgreSQL optional through `SIGNMASTER_DATABASE_URL`.
- **Settings** (`config.py`): environment variables with the `SIGNMASTER_` prefix, or a
  `signmaster.env` file in the data folder.
- **Schedule engine** (`schedule_engine.py`): resolves schedules, dayparts, priorities, public
  holidays (`holidays` package) and fallback chains for a player at a time in its time zone.
- **Manifests** (`manifest.py`): everything a player needs, with content hashes. A deployment
  publishes a manifest; players fetch it with ETags.
- **Media** (`media_processing.py`): uploads are hashed, probed and thumbnailed with ffmpeg;
  PDF pages become images with poppler, and presentations are converted to PDF first with
  LibreOffice (`documents.py`). WebP stays WebP; players that don't list `webp` in their
  `image_formats` capability get the `compat` PNG, JPEG or GIF copy instead.
- **Data sources** (`datasources.py`, `integrations.py`): fetched on the server on a timer and
  cached, so players never hold third-party credentials.
- **Health** (`health.py`): turns heartbeat telemetry into alerts that open and close by
  themselves.
- **Emergency** (`emergency.py`): broadcasts pushed over WebSocket and included in manifests, so
  players that reconnect still see them.
- **Wayfinding** (`wayfinding.py`): computes arrow directions from destination and screen
  positions and the screen's facing.
- **Recommendations** (`recommend.py`): template scoring and the design check.
- **Backups** (`backup.py`): consistent SQLite snapshot plus media, optionally encrypted.
- **Events** (`events.py`, `webhooks.py`): one internal event bus feeding dashboard WebSockets,
  webhooks and MQTT.

## Player (`player`)

TypeScript, no framework, built with esbuild into a single `player.js`.

- `main.ts`: start-up, pairing, manifest sync, heartbeats, commands, emergency overlay.
- `schedule.ts`: evaluates the manifest locally, so playback continues offline.
- `sequencer.ts`: playlists, rotation, transitions, sync groups.
- `renderer.ts`, `widgets-extra.ts`: draw Studio layouts and widgets. The dashboard Studio preview
  uses the same renderer.
- `downloader.ts`, `store.ts`, `sha256.ts`: resumable downloads into IndexedDB with integrity
  checks.
- `health.ts`: storage, dropped frames, stalls, memory.
- `platform/`: detects `window.signmasterNative` and other platform APIs.

## Dashboard (`web`)

React 18 and TypeScript with Vite. Pages in `src/pages`, the Studio editor in `src/studio`.
Talks only to `/api/v1` with the session cookie.

## Platform packages (`platforms`)

- `electron/`: Windows and Linux app. Loads the player from an `app://` origin, adds kiosk mode,
  multi-display spanning and native helpers (`native.js`).
- `android/`: Kotlin app with a WebView served through `WebViewAssetLoader`, plus a JavaScript
  bridge (`SignmasterBridge.kt`).
- `tizen/`, `webos/`, `brightsign/`: the player plus a bridge to each vendor's API.
- `package.mjs`: copies the built player and fonts into a platform package and optionally embeds
  the server address and enrolment key.

See [PLAYER_PROTOCOL.md](PLAYER_PROTOCOL.md) for the wire protocol and bridge.

## Repository layout

| Folder | Contents |
|---|---|
| `server/` | Python server, tests, built-in templates |
| `player/` | HTML5 player and its tests |
| `web/` | Dashboard |
| `platforms/` | Platform player packages |
| `packaging/` | Windows installer, Ubuntu installer, Dockerfile |
| `simulator/` | Simulates many players against a server, for load and demo |
| `e2e/` | End-to-end test with a real server and Chromium |
| `tools/` | Template generator |
| `docs/` | Documentation and screenshots |
