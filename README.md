# Signmaster

Self-hosted digital signage. Run the server on your own Windows PC, Ubuntu machine or Docker
host, then point any screen at it: a browser, a Windows or Linux PC, an Android box, a Samsung
Tizen or LG webOS display, or a BrightSign player. Design layouts in the built-in Studio, schedule
them by site, group or screen, and send emergency messages to every screen at once.

![Dashboard](docs/screenshots/dashboard.png)

## Download

Every release publishes these files. The links always point to the newest release.

| What | File | Install guide |
|---|---|---|
| Server for Windows 10/11 and Server 2019+ | [SIGNMASTER-Server-Setup.exe](https://github.com/catalyst-91/SignMaster/releases/latest/download/SIGNMASTER-Server-Setup.exe) | [Windows server](docs/install/windows-server.md) |
| Server for Ubuntu 22.04/24.04 | [signmaster-server-linux.tar.gz](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-server-linux.tar.gz) | [Ubuntu server](docs/install/ubuntu-server.md) |
| Server for Mac (Apple silicon and Intel) | [signmaster-server-macos.tar.gz](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-server-macos.tar.gz) (from the next release) | [macOS server](docs/install/macos-server.md) |
| Server as a Docker image | `docker pull ghcr.io/catalyst-91/signmaster:latest` | [Docker](docs/install/docker.md) |
| Server in the cloud, screens at other sites | Docker + Caddy for HTTPS | [Cloud server](docs/install/cloud-docker.md), [Oracle Cloud](docs/install/oracle-cloud.md) |
| Player for Windows | [SignmasterPlayer-Setup.exe](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-Setup.exe) | [Windows player](docs/install/windows-player.md) |
| Player for Mac (Apple silicon and Intel) | [Apple silicon .dmg](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-mac-arm64.dmg), [Intel .dmg](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-mac-x64.dmg) (from the next release) | [macOS player](docs/install/macos-player.md) |
| Player for Linux PCs and Raspberry Pi 4/5 | PC: [AppImage](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-x86_64.AppImage), [.deb](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-amd64.deb); Pi: [AppImage](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-arm64.AppImage), [.deb](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-arm64.deb) | [Linux player](docs/install/linux-player.md) |
| Player for Android, Android TV and Philips | [signmaster-player.apk](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player.apk) | [Android](docs/install/android.md) |
| Player for Samsung (Tizen 4.0+ signage) | [signmaster-player.wgt](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player.wgt) (sign before use) | [Samsung Tizen](docs/install/samsung-tizen.md) |
| Player for LG (webOS Signage) | [signmaster-webos-app.zip](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-webos-app.zip) | [LG webOS](docs/install/lg-webos.md) |
| Player for BrightSign | [signmaster-brightsign.zip](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-brightsign.zip) | [BrightSign](docs/install/brightsign.md) |
| Any screen with a browser | Open `http://<server>:8080/player` | [Browser player](docs/install/browser-player.md) |

Checksums are in `SHA256SUMS.txt` on each release. Release files are built by
[GitHub Actions](.github/workflows/release.yml) when a version tag is pushed; see
[BUILD_STATUS](docs/BUILD_STATUS.md) for what has and hasn't been built and tested so far.

Once installed, the server and the Windows, Linux (AppImage) and Android players keep themselves up
to date overnight, after checking each download against the release's checksums. See
[Automatic updates](docs/UPDATES.md).

## Quick start

On Ubuntu or any machine with Docker:

```bash
docker run -d --name signmaster -p 8080:8080 -p 8089:8089/udp -v signmaster-data:/data ghcr.io/catalyst-91/signmaster:latest
```

Then open `http://<server-ip>:8080`, create the administrator account, and open
`http://<server-ip>:8080/player` on a screen. The screen shows a pairing code; enter it under
**Players → Pair a player**.

On Windows, run `SIGNMASTER-Server-Setup.exe` instead. It installs a Windows service, opens the
firewall ports and asks for the administrator account.

## Training videos

Short videos with captions show how it all works. Click a picture to play it.

| | |
|---|---|
| [![How SIGNMASTER works](docs/videos/1-how-it-works.jpg)](docs/videos/1-how-it-works.mp4)<br>**1. How SIGNMASTER works** (1 min) | [![Set up the cloud server](docs/videos/2-cloud-setup.jpg)](docs/videos/2-cloud-setup.mp4)<br>**2. Set up the cloud server** (1.5 min) |
| [![Connect and pair a player](docs/videos/3-pair-players.jpg)](docs/videos/3-pair-players.mp4)<br>**3. Connect and pair a player** (1 min) | [![Create and publish content](docs/videos/4-publish-content.jpg)](docs/videos/4-publish-content.mp4)<br>**4. Create and publish content** (1.5 min) |

What's new in 1.1 to 1.2.1, in three more:

| | |
|---|---|
| [![Venues and screen setup](docs/videos/5-venues-screens.jpg)](docs/videos/5-venues-screens.mp4)<br>**5. Venues and screen setup** (75 s) | [![Engage people at the screen](docs/videos/6-engage-people.jpg)](docs/videos/6-engage-people.mp4)<br>**6. Engage people at the screen** (75 s) |
| [![Run it safely](docs/videos/7-run-safely.jpg)](docs/videos/7-run-safely.mp4)<br>**7. Run it safely** (75 s) | |

The written guides go into more detail: [cloud server](docs/install/cloud-docker.md),
[Oracle Cloud](docs/install/oracle-cloud.md) and the [user guide](docs/USER_GUIDE.md). The videos
are made from real screenshots; [`training-videos/`](training-videos/README.md) explains how to
re-make them after the app changes.

## What it does

### Design

- **Studio**: drag-and-drop layouts at any resolution, with text, images, video, background
  music, playlists inside zones, clocks, countdowns, count-ups, weather, rain radar, news, QR codes,
  menus, directions, agendas, room status, social feeds, Google Slides, PowerPoint, Power BI,
  YouTube and web pages. Includes a timeline, undo, and a preview that plays exactly like a player.
- **243 templates** in landscape and portrait: menu boards, information boards, window signage,
  conference countdowns and speaker screens, sponsor walls, directions, meeting-room signs,
  leaderboards, safety count-ups, quotes and more, each in several colour themes.
- **Design recommendations**: say what the screen is for, how far away people stand and the
  screen size. Signmaster suggests templates and gives the text sizes and word count that will
  read well. **Design check** reviews any layout for small text, poor contrast, too many words and
  unfinished widgets.
- **Show something now** and **Recently deleted**: put content on chosen screens for a set time,
  and get back deleted media, layouts and playlists for 30 days.
- **Guest screen sharing**: turn it on for a screen for a set time and a visitor on the same
  Wi-Fi shares their laptop screen from the browser with a code, nothing to install. Optional
  AirPlay on Linux players with UxPlay (experimental).
- **Phone view**: `/m` on a phone sends and clears emergency messages, shows which screens need
  a look (with reload, screenshot and restart), flips switches and approves content. Add it to the
  home screen like an app.
- **Writing help** (optional): **Help me write** on text and tickers suggests wording that fits
  the box, makes text shorter or friendlier, fixes spelling and translates, using Claude with your
  own Anthropic API key. Off until an admin adds a key.
- **Font library**: 54 open-licence fonts, bundled so players work offline.
- **Touch screens**: buttons and pop-up panels in the Studio; a tap can show or hide elements, or
  jump to another layout, playlist or file. Players return to the schedule after a quiet period.

![Templates and recommendations](docs/screenshots/templates.png)

![Studio](docs/screenshots/studio.png)

### Schedule and deliver

- Schedule a playlist, a layout or a single file by date, time, weekday and priority, per site,
  group or player, with public holidays (Australia/Brisbane by default).
- **Fallback content** for when nothing is scheduled: per player, per site, or for everyone, then
  a screensaver (clock, clock on wallpaper, wallpaper, quotes or black).
- Staged rollouts with preflight checks, approval workflow, campaigns and proof-of-play reports.
- **Offline playback**: players download everything they need and keep playing without the server.

![Schedule](docs/screenshots/schedule.png)

### Respond

- **Emergency messages**: one click shows a full-screen or banner alert on every screen, a site, a
  group or chosen players. It overrides schedules and blackouts and wakes sleeping displays. Presets
  for evacuation, lockdown, shelter in place, medical and all clear.

![Emergency message](docs/screenshots/emergency.png)

### Screens

- **Wayfinding**: enter destinations once per site and each screen's position and facing. Arrows
  point the right way on every screen automatically.
- **Conditional content**: play a schedule only while it's raining, stock is low, a switch is on
  or a sensor reads above a level. Switches and sensors can be driven by any system through a
  private link.
- **Sharing downloads at a site**: Windows and Linux players pass new content to each other over
  the local network, so each file comes over the internet once.
- **Screen walls and video walls**: join several screens into one picture, like fast-food menu
  boards. Pick an arrangement, choose which player is in each spot, and design one layout in the
  Studio with each screen outlined. Screens change in step, with frame-gap compensation. One player
  can also drive several outputs.
- **Audio output**: choose HDMI, the 3.5 mm jack, optical or USB per player, or mute it.
- **Health feedback**: players report low storage, dropped frames, stalled or failed playback,
  memory pressure and download failures, which raise and clear alerts on their own.

![Directions](docs/screenshots/player-directions.png)

### Connect

RSS, weather (Open-Meteo), rain radar (RainViewer), Google Sheets, Google Slides, Google and
Microsoft calendars (iCal and Microsoft Graph), Microsoft 365 files, Power BI, Salesforce (SOQL),
Instagram and Instagram Business, LinkedIn, X, YouTube, JSON URLs, push data from your own systems,
motivational quotes and a QR code generator. See [Third-party services](docs/THIRD_PARTY.md) for
which need accounts or cost money.

| | |
|---|---|
| ![Player playback settings](docs/screenshots/player-playback.png) | ![QR codes](docs/screenshots/qr.png) |
| ![Café menu on a portrait screen](docs/screenshots/output-menu.png) | ![Conference countdown](docs/screenshots/output-countdown.jpg) |
| ![Site directions](docs/screenshots/site-directions.png) | ![Monitoring wall](docs/screenshots/monitoring.png) |

### Secure

Two-factor sign-in with any authenticator app, with recovery codes and an option to require it,
and passkeys (Face ID, Touch ID, Windows Hello, a phone or a security key).
Alerts by email, Teams, Slack or text message when a screen goes offline, plus a daily summary.
Sign in with Microsoft 365, Google, Apple, Okta or any OpenID Connect provider, several at once. Roles, site
access limits, an audit log, and integration secrets encrypted at rest. See
[Security](docs/SECURITY.md).

## Platform support

The HTML5 player is the same on every platform; each platform adds a small native bridge for
power, screenshots and audio routing. "Tested" below means automated tests in this repository.
No physical signage hardware has been tested yet.

| Platform | Status |
|---|---|
| Browser (Chrome, Edge, Firefox, Safari) | Tested with Playwright (Chromium) |
| Windows and Linux player (Electron) | Native helpers unit-tested; app not yet run on hardware |
| Android, Android TV, Philips Android SoC | Builds in CI; not yet tested on a device |
| Samsung Tizen, LG webOS | Packaged player tested in a browser from `file://`; not yet on a display |
| BrightSign | Package builds; not yet tested on a player |

Full detail: [COMPATIBILITY](docs/COMPATIBILITY.md).

## Documentation

- Install: [Windows server](docs/install/windows-server.md), [Ubuntu server](docs/install/ubuntu-server.md),
  [Docker](docs/install/docker.md), [Cloud server](docs/install/cloud-docker.md), [Oracle Cloud](docs/install/oracle-cloud.md), [macOS server](docs/install/macos-server.md), [Windows player](docs/install/windows-player.md), [macOS player](docs/install/macos-player.md),
  [Linux player](docs/install/linux-player.md), [Android](docs/install/android.md),
  [Samsung Tizen](docs/install/samsung-tizen.md), [LG webOS](docs/install/lg-webos.md),
  [BrightSign](docs/install/brightsign.md), [Browser](docs/install/browser-player.md)
- [User guide and how-tos](docs/USER_GUIDE.md), [Automatic updates](docs/UPDATES.md), [Backup and recovery](docs/BACKUP_RECOVERY.md)
- [Architecture](docs/ARCHITECTURE.md), [Player protocol](docs/PLAYER_PROTOCOL.md), [Studio format](docs/STUDIO_FORMAT.md)
- [Security](docs/SECURITY.md), [Privacy policy (Android player)](docs/PRIVACY.md), [Third-party services](docs/THIRD_PARTY.md)
- Publishing: [Android signing](docs/store/android-signing.md), [Google Play](docs/store/google-play.md), [Samsung certificate](docs/store/samsung-certificate.md)
- [Test results](docs/TEST_RESULTS.md), [Build status](docs/BUILD_STATUS.md), [Roadmap](docs/ROADMAP.md), [Changelog](docs/CHANGELOG.md)

## Build from source

```bash
git clone https://github.com/catalyst-91/SignMaster.git && cd SignMaster
```

```bash
cd player && npm ci && npm run build && cd ../web && npm ci && npm run build && cd ..
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt -e server
```

```bash
.venv/bin/signmaster run
```

Tests: `cd server && ../.venv/bin/python -m pytest`, `cd player && npm test`,
`cd platforms/electron && npm test`. Node.js 18 or later and Python 3.11 or later are required.

## Licence

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the copyright notice. Bundled fonts are
under the SIL Open Font License or Apache 2.0; each font's licence is listed in
`server/signmaster/static/fonts/fonts.json` after a build.
