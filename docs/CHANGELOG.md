# Changelog

## 1.3.0 (12 December 2026)

- **Invite people by email.** Under **People**, enter someone's email, role and sites. They're
  emailed their username and a random temporary password, which works for 7 days and must be
  changed at their first sign-in (the dashboard and server now both insist on it).
  **Resend invite** sends a fresh one.
- **Super admins.** A new top role that manages admins and everyone else across every site.
  Admins are now kept to the sites they're given and manage the people below them there. When
  you update, every existing admin becomes a super admin, so nobody loses access.
- **Site admins.** A new role that runs its own sites, including adding and managing the people
  there, without server-wide settings.
- **Turn features off per person.** Untick uploads, schedules, show now, approvals, screen setup,
  reports or any optional feature for one person, whatever their role allows.
- **Put photos and files on screens from your phone.** In the phone view, take a photo or video or
  choose files (photos, videos, PDFs, PowerPoint). They upload while you tick the screens, then
  **Show now** for a set time or **Add to the schedule** with dates, days and hours. Several files,
  or a PDF or presentation, play as one playlist.
- **PowerPoint and PDF uploads.** Upload PPTX, PPT, PPS, PPSX or ODP presentations and PDFs to
  the Media library. Each slide or page becomes an image, and a playlist named after the file
  shows them in order (10 seconds each; change it before uploading, or turn the playlist off).
  **Replace file** updates the same playlist. Approving the file approves its pages too.
  PowerPoint needs LibreOffice on the server: Docker, Ubuntu and macOS installs now include it,
  and Windows uses it once it's installed.
- **WebP first.** WebP images are played as WebP, so they stay small, and animated WebP stays
  animated (before, both were turned into a still PNG). Players report the image formats they
  decode; only those that can't show WebP get a PNG, JPEG or GIF copy.
- **Choose many files at once.** Select or drop any number of files in the Media library; three
  upload at a time, each with its own progress. In the Studio, **Import design** takes several
  images, PDFs and presentations together, in the order you set, as one playlist of layouts.
- **Fixed:** PDF import on Windows now finds the poppler copy the installer adds.

## 1.2.1 (10 December 2026)

Eight new optional features, each off until turned on under **Settings → Advanced**, and a fix for
the 1.2.0 release build.

- **Phone handoff.** A QR code on a layout set to `{handoff}` opens, on a phone, what that screen is
  showing at that moment: a title, text and link for each layout or media file, or the screen's own
  text. Scans are counted per day; nobody is identified.
- **Queues and call staff.** People take a number on their phone from a QR code and watch their
  place. Staff call the next number, and screens showing the queue update straight away. People at
  a touch screen can ask for staff; the call shows in the dashboard and goes out as a new **Call
  staff** alert.
- **Voice and swipe control.** Swipe left or right through a playlist, swipe up for help, or say
  "next", "back", "start over" or "help" on players with speech recognition.
- **Floor plan.** Every screen at a site on its floor plan, with whether it's online, what it's
  showing and which way it faces. Click to place a screen.
- **Alert routing.** Rules decide which channels hear about which alerts, by site, hours and day,
  in each site's own time. **Try it** shows who would be told, without sending anything.
- **Change history.** Every save of playlists, layouts, schedules, screen settings and server
  settings is kept as a version. See what changed between any two versions, and restore an old one.
- **Theme and ambient mode.** Brand colours that layouts follow: pick a theme swatch in the Studio,
  and changing the theme recolours every layout using it, per site if you like. Ambient mode shows
  calm, dimmed content at quiet times, checked on the screen's own clock so it works offline.
- **Beacon-triggered content.** When a Bluetooth beacon comes near a screen, it shows chosen
  content for a few minutes, then waits before showing it again. It never replaces content a person
  chose. Sightings come from a scanner with an API key; a simulated beacon is included for trying
  rules. Real scanners haven't been tested.
- **Fixed:** the macOS player build failed in the 1.2.0 release, so that release has no downloads.
  The Intel and Apple silicon disk images were built at the same time and macOS couldn't unmount
  one of them. They're now built one after the other, with a retry, and every change now builds the
  disk images on a Mac exactly as a release does.
- **Fixed:** on the **Requests** page, the Approve, Reject and Mark done buttons never appeared.

## 1.2.0 (10 December 2026)

This release also contains everything listed for 1.1.1, whose downloads were never published
because its build failed.

- **Venue Event Mode** (turn it on under **Settings → Advanced**). Room door screens and wayfinding
  screens driven by room bookings, for conference centres, hotels, universities and offices.
  - Bookings can run past midnight and handle daylight-saving changes.
  - Wayfinding arrows keep pointing the right way however the screen is rotated.
  - Routes import and export as CSV.
  - Screens keep showing today's bookings offline.
- **Set a screen up from the screen.** Press **Ctrl+Alt+S**, or tap a corner five times, and enter
  the setup PIN. Then set:
  - orientation, including **upside down** for screens mounted the other way up;
  - sizing, a safe area and text size;
  - the server to use, and whether to start with the computer;
  - a **test pattern** to check the picture lines up.

  Admins can lock the panel, change the PIN and push settings from **Players → Screen setup**.
- **Two servers per screen.** Server profiles under **Settings** give a primary and a secondary
  address, by default, per site or per screen. Screens carry on through the secondary when the
  primary stops answering, and go back when it returns.
- **Start with the computer.** Players start at login or boot and resume playing after a restart or
  power cut. It can be turned off per screen.
- **Blank screens now.** A kill switch on the **Emergency messages** page turns chosen screens, or
  every screen, black within seconds, above every schedule. It's always available to people who
  can control displays.
- **Advertiser rules** (optional):
  - competing brands are kept apart, including where the loop restarts;
  - advertisers get the share of airtime they were sold;
  - airtime can be booked ahead with no overbooking;
  - a loop can be checked before it plays;
  - schedules can be written as a sentence and confirmed before they're saved.
- **Content rules by place and time** (optional):
  - keep alcohol, gambling, age-restricted, political or tobacco content away from tagged sites
    during set hours, with screens checking their own clock so it holds offline;
  - layout checks for contrast, text size, safe area and flashing;
  - a record of where each file came from.
- **Extra reliability** (optional):
  - staggered downloads after a power cut;
  - fallback content after too long without a server;
  - burn-in protection;
  - automatic rollback of new content that keeps failing;
  - spare screens that cover for one that goes offline;
  - one alert for a site-wide outage;
  - a one-time link for whoever is on site.
- **Insights** (optional):
  - tamper-evident proof of play, sealed daily and checkable;
  - unusual changes in plays, scans or people counted;
  - cost and return;
  - airtime suggestions learned from results;
  - anonymous people counts, which are counts only and can be simulated for testing.
- **Live polls, staff requests and a moderated photo wall** (optional). Nothing from the public
  reaches a screen until it's approved.
- **Several languages** (optional). Add translations to Studio text and choose each screen's
  language.
- **Lighting and building links** (optional):
  - lighting cues over Art-Net;
  - building events such as a lift out of service can turn a condition on or off.

  Hardware drivers are simulated except Art-Net, which hasn't been tried with real equipment: see
  [HARDWARE_DRIVERS.md](HARDWARE_DRIVERS.md).
- **Releases.**
  - The player's Windows tests now run on every change, which would have caught the failure that
    stopped 1.1.1.
  - One failing platform no longer cancels the others.
  - A tag written as `v.1.2.0` or `V1.2.0` is read correctly, and a tag that isn't a version stops
    the release with a clear message instead of building downloads with the wrong version.
- **Fixed:** the macOS self-update test failed on Windows because of path separators.

### Also in this release (first listed for 1.1.1)

- **Passkeys.** Add a passkey under **Settings → Your account** and sign in with Face ID, Touch
  ID, Windows Hello, your phone or a security key, with no password or code. A passkey counts as
  two-factor sign-in.
- **Sign in with Apple, and several sign-in providers.** Add as many sign-in buttons as you need
  (Microsoft 365, Google, Apple, Okta or any OpenID Connect provider), each with its own allowed
  domains and new-account settings. One person can use more than one. An existing single sign-on
  setup carries over unchanged.
- **Guest screen sharing.** Turn it on for a screen from **Players → Remote control** or the phone
  view, for a set time. A visitor on the same network opens the link or scans the QR code on the
  screen, types the code and shares their laptop screen from the browser, with nothing to install.
  The picture goes straight to the screen over the local network. Linux players with UxPlay can
  also accept AirPlay from iPhones, iPads and Macs (experimental, not yet tried with real Apple
  devices). Needs an https address for the guest page.
- **Show something now.** Put a design, playlist or file on chosen screens for 15 minutes to 2
  hours, from **Displays** or the phone view. Screens go back to their schedule by themselves when
  the time is up, even offline. Emergency messages still take priority.
- **Recently deleted.** Deleted media, layouts and playlists are kept for 30 days under
  **Content → Recently deleted**. Restore one and it goes straight back into the playlists and
  schedules that used it. Admins can delete items for good sooner; after 30 days they're removed
  automatically.
- **Share a preview.** In the Studio, **Share preview** makes a private link that plays the layout
  without signing in, for a manager or client to check. They can press **Looks good** or **Needs
  changes** with a comment, and it shows up back in the Studio. Links work for 1 to 30 days and can
  be stopped at any time; you can see how often each was opened.
- **QR codes that count scans.** Under **QR codes → Codes that count scans**, make a short link that
  counts each scan and sends the phone on to your web address. See scans today, this week, in 30
  days and per day, change the address later without reprinting, and pick the link for a QR code in
  the Studio. Only a count per day is stored: no addresses, devices or cookies.
- **Mac player and server.** A player for Macs (separate downloads for Apple silicon and Intel) that
  runs full screen, starts at sign-in, restarts, sleeps the display on schedule and updates itself.
  The server installs on a Mac with `install-macos.sh` as a background service. Both are checked
  on GitHub's Mac machines but haven't been used on a real Mac yet, and the player isn't signed by
  Apple, so it's opened from **Privacy & Security** the first time.
- **Pop-up after signing in.** After an update, everyone sees what's new once. Admins also hear
  when an update is waiting, with its notes, when it will install by itself, and **Install now**.
- **Quick search.** Press **Ctrl+K** (**⌘K** on a Mac), or **Search** at the top, and type part of
  a name to jump to any screen, layout, playlist, media file, schedule, site or page.

## 1.1.0 (9 December 2026)

- **Phone view.** Open `/m` on a phone for the urgent things: which screens are offline or have a
  problem (reload, show name, screenshot, restart), send or clear an emergency message for every
  screen or one site, flip condition switches, and approve or reject waiting content. It can be
  added to the home screen like an app, and uses the same sign-in and permissions as the dashboard.
- **Writing help in the Studio.** Text and tickers get a **Help me write** button: write new
  wording from a short description (sized to fit the box), make text shorter, friendlier or bolder,
  fix spelling, or translate it, with three suggestions to pick from. It uses Claude through an
  Anthropic API key an admin saves under **Settings → Writing help**; it's off until then. The key is
  stored encrypted, and only the words being worked on and other words on the same layout are sent.
- **Content that ends on a date.** Layouts can now have an end date like media, and players stop
  showing expired media and layouts on time by themselves, even offline (before, expired media
  only dropped out at the next publish). The Dashboard has a **Coming down soon** panel, the Media
  library and Studio mark items ending soon, and notification channels can get a **Monday digest**
  of what's ending, what expired but is still in use, and what's waiting for approval.
- **Sharing downloads between players.** Turn it on for a site and Windows and Linux players pass
  new content to each other over the local network, so each file comes over the internet once.
  Peers need the site's key, every file is still checked against its SHA-256, and anything a peer
  can't provide comes from the server. The Sites page shows how much came over the local network.
- **Conditional content.** Schedules can play only while a condition is true (or false): the
  weather (rain, snow, storms, sunshine, temperature, wind, humidity, chance of rain), a value in
  any data source, a switch turned on from the dashboard or by a private link, or a sensor reading
  posted to a private link. Switches can turn themselves off, and sensors can count as not true when
  readings stop. Players get changes straight away and keep the last states offline. Set them up
  under **Content → Conditions**, then pick one under **Only play when** in a schedule.
- **Screen walls.** Join several screens into one picture, like fast-food menu boards. Pick an
  arrangement (for example three portrait screens in a row), choose which player is in each spot
  and set the frame gaps. Saving sets every player's position, orientation and sync group, and
  makes a player group for scheduling. **Show screen numbers** puts each screen's number on it,
  and **Design a layout for this wall** opens a wall-sized layout in the Studio with each screen
  outlined. Find it under **Operate → Screen walls**.
- **Menu prices from your till.** New point-of-sale data sources for Square, Shopify and
  Lightspeed Retail (X-Series). A menu can take its whole item list from the till, or keep its own
  design and take only prices and sold-out items, matched by name or SKU.
- **Notifications.** Send alerts by email, to a Microsoft Teams or Slack channel, or by text
  message (Twilio) when a screen has been offline for a set number of minutes (and again when it's
  back), when a player health alert opens, when an emergency message goes out or is cleared, or
  when a screen can't apply new content. Channels can also get a daily summary, and can be limited
  to particular sites. Set them up under **Administer → Notifications**.
- **A friendlier dashboard.** New light look by default: a blueberry menu, sunflower buttons,
  rounder shapes, the Bricolage Grotesque and Figtree typefaces, and a greeting on the Dashboard
  that says how your screens are doing. The dark theme (moon button, top right) uses the same
  colours at night.
- **Two-factor sign-in.** Anyone can turn it on under **Settings → Your account** with an
  authenticator app (Microsoft Authenticator, Google Authenticator, 1Password and others). Ten
  single-use recovery codes cover a lost phone, and an administrator can reset it from **Users**.
  Administrators can require it for admins or for everyone (**Settings → Sign-in security**).
- **Single sign-on** with Microsoft 365 (Entra ID), Google Workspace or any OpenID Connect
  provider. People are matched by email; new accounts can be created on first sign-in, limited to
  your email domains.

## 1.0.2 (9 December 2026)

- New guide: [Run SIGNMASTER in the cloud](install/cloud-docker.md), with a ready-made Compose file
  and Caddyfile (`packaging/docker/cloud/`) that give the server automatic HTTPS for players at
  other sites.
- New guide: [Run SIGNMASTER on Oracle Cloud](install/oracle-cloud.md), including the free Ampere
  instances.
- The Docker image is now built for arm64 as well as x86 (Oracle Cloud Ampere, AWS Graviton,
  Raspberry Pi 4 and 5). CI builds and health-checks the arm64 image.
- `SIGNMASTER_TRUSTED_PROXIES`: behind a reverse proxy, rate limits and the audit log now use each
  visitor's real address. Before, every player behind the proxy shared one pairing rate limit.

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
