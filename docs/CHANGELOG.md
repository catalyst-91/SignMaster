# Changelog

## Unreleased

**Cloud and NAS hosting**

- New `packaging/nas` Docker Compose setup for Synology, QNAP, Unraid, TrueNAS or any offsite
  Docker host, with a Cloudflare Tunnel or Caddy (automatic HTTPS) container. Guide:
  [docs/install/nas.md](install/nas.md).
- `SIGNMASTER_PUBLIC_URL` puts the server in cloud mode: the dashboard shows and hands out the
  public address for pairing and enrolment keys.
- `SIGNMASTER_TRUSTED_PROXIES` trusts forwarded headers from a tunnel or reverse proxy, so audit
  logs and login limits see real addresses. Session cookies are marked Secure on HTTPS requests
  while plain-HTTP local access keeps working.
- The Docker image is published for linux/arm64 as well as linux/amd64.

**Variable message signs (groundwork, off by default)**

- Sign profiles, messages, fit checks, NTCIP 1203 MULTI encoding and parsing, a driver interface
  with a virtual sign, and `/api/v1/vms/*` routes behind `SIGNMASTER_VMS_ENABLED`. See
  [docs/VMS.md](VMS.md).

## 1.0.0 (8 December 2026)

First major release.

**Updates**

- The server checks GitHub Releases twice a day and installs new versions in a nightly window:
  silently on Windows, with automatic rollback on Ubuntu; Docker installs are told the command.
  Every download is checked against the release's SHA256SUMS.txt, and a backup is taken first.
- Windows and Linux (AppImage) players and the sideloaded Android APK update themselves from files
  the server caches; browser players reload after a server update. System → Updates in the
  dashboard shows the state and settings.

**Server**

- Windows service installer, Ubuntu install script and Docker image.
- Accounts with roles and site access, audit log, API keys, webhooks and MQTT events.
- Pairing codes, enrolment keys for bulk provisioning, LAN discovery.
- Media library with ffmpeg thumbnails and PDF conversion.
- Playlists with rotation, schedules with priorities, dayparts and public holidays
  (Australia/Brisbane by default), direct scheduling of a layout or a single file.
- Fallback content per player, site or server, then screensavers (clock, clock on wallpaper,
  wallpaper, quotes, black).
- Staged deployments with preflight checks and approval, campaigns, proof-of-play reports.
- Emergency messages with presets, full screen or banner, by site, group or player.
- Player health alerts: storage, dropped frames, stalls, playback failures, memory, downloads.
- Wayfinding from destination positions and each screen's location and facing.
- Integrations: RSS, Open-Meteo weather, RainViewer radar, JSON, push data, quotes, Google
  Sheets, Google Slides, iCal calendars, Microsoft Graph, Power BI, Microsoft 365 embeds,
  Salesforce, Instagram, Instagram Business, LinkedIn, X, YouTube.
- 243 templates in landscape and portrait, purpose-based recommendations and design check.
- QR code generator.
- Encrypted backups, automatic backups, `signmaster doctor`.

**Player**

- One HTML5 player for every platform, with offline playback from IndexedDB and SHA-256 checks.
- Widgets: clock, date, countdown, count-up, weather, radar, feeds, tickers, calendars, tables,
  menus, social posts, quotes, QR codes, wayfinding arrows, YouTube, Google Slides, Office, Power
  BI, web pages, background audio.
- Touch actions, video wall tiling with bezel compensation, sync groups, audio output selection.
- Packages for Windows and Linux (Electron), Android, Samsung Tizen, LG webOS and BrightSign.

**Dashboard**

- Dashboard, monitoring wall, players, displays, sites and groups, media, Studio, playlists,
  schedule, campaigns, QR codes, emergency messages, deployments, reports, users, integrations,
  settings, system.
- Studio with timeline, undo, touch actions, font library of 54 fonts and live preview.
- Dark and light themes.
