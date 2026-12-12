# User guide

How to do the common jobs in the Signmaster dashboard. To install the server or a player, see the
[install guides](../README.md#documentation).

## Connect your first screen

1. Open `http://<server>:8080/player` on the screen, or install a player app.
2. The screen shows an 8-character pairing code.
3. In the dashboard: **Players → Pair a player**. Enter the code, a name, and the site and groups
   the screen belongs to.

To set up many screens without pairing codes, create an enrolment key under **Integrations → Bulk
provisioning**, with the site, groups and settings new players should get. Put the server address
and key on each player (the install guides show how for each platform).

## Put something on screen

The quickest way: upload a picture or video under **Media library**, then **Schedule → New
schedule**, choose **Single file**, pick it, and choose the screens.

Usually you'll build a **playlist** (**Playlists → New playlist**) of files and layouts that
rotate, each with its own duration. Playlists can shuffle, play items only on certain days or
times, and play a different item each time through ("rotation").

### Uploading files

Choose or drop as many files as you like at once. The library takes images (WebP, PNG, JPEG, GIF,
SVG), video, audio, PDFs and PowerPoint presentations (PPTX, PPT, PPS, PPSX, and ODP from
LibreOffice).

- **WebP** is played as WebP, animation included, so it stays small. Players too old to say they can
  show WebP get a PNG, JPEG or GIF copy instead, made for you on upload.
- **PDFs and PowerPoint files** become one picture per page or slide, plus a playlist named after
  the file that shows each for 10 seconds. Before uploading, you can change the seconds or turn
  the playlist off. Upload a new version with **Replace file** and the same playlist is updated.
  Animations, transitions and embedded video in a presentation aren't kept; each slide shows as it
  looks when it's finished building.
- PowerPoint needs LibreOffice on the server. Docker, Ubuntu and macOS installs include it; on
  Windows, install [LibreOffice](https://www.libreoffice.org/download/) and restart the SIGNMASTER
  service. Until then, save presentations as PDF.

In the Studio, **Import design** takes several files too: images, PDFs and presentations in the
order you choose, each image, page and slide as its own layout, all in one playlist.

## Design a layout in the Studio

1. **Studio → Templates.** Pick what the screen is for, for example *Menu board* or *Events*.
2. Enter how far away people stand and the screen size. Signmaster recommends templates and shows
   the text sizes that will read well from there.
3. Click a template, name it, and **Create and open**.
4. Click any element to edit it in the panel on the right. Drag to move, use the handles to resize.
5. **Design check** (top bar) lists text that is too small or too low in contrast, too many words,
   and widgets that still need setting up. Click **Select** on a finding to jump to the element.
6. **Save**. Add the layout to a playlist, or schedule it directly.

Every template comes in landscape and portrait. Fonts come from the built-in library of 54
open-licence fonts, which are sent to players so they work offline.

### Share a preview for approval

Press **Share preview** at the top of the Studio, optionally say who it's for, choose how long the
link works (1 to 30 days) and press **Make a link**. Copy the link straight away: it's only shown
once. Whoever opens it sees the layout play as it would on the screen, without signing in, and can
press **Looks good** or **Needs changes** with a comment. Their answers, and how many times the link
was opened, show under **Share preview**. Press **Stop link** to turn a link off early; deleting the
layout also stops its links. The link shows the last saved version, and works even before the
layout is approved, since that's what it's for.

### Writing help

Text and ticker elements have a **Help me write** button once an admin turns writing help on. It
uses Claude, from Anthropic, to suggest wording:

- **Write new**: describe what the sign is for ("lunch special, soup and a roll, $9.50") and get
  three ideas sized to fit the box at its current font size.
- **Shorter**, **Friendlier**, **Bolder**: three rewrites of the text already in the box.
- **Fix spelling**: corrects spelling and grammar, changing as little as possible.
- **Translate**: into any language you type.

Click **Use this** to put a suggestion in the box; **Undo** brings the old text back. Suggestions
keep the prices, times and names you gave, but always check them before publishing.

**Turning it on (admins):** **Settings → Writing help**, paste an Anthropic API key and **Save
key**. Get a key from the Claude Console (console.anthropic.com) under **API keys**; usage is billed
to that Anthropic account. The key is checked, stored encrypted and never shown again. Only the
words in the box, what was typed in the request, the layout's name and other words on the same
layout are sent to Anthropic. Editors and admins can use it; viewers can't. Each person can ask
up to 20 times a minute.

## Menu boards

Start from a template under **Studio → Templates → Menu board**. The **Menu** element holds
sections and items with prices, descriptions and dietary tags. Edit them in the panel on the
right.

To keep prices in a spreadsheet instead, connect a Google Sheet under **Integrations → Data
sources**, then set the menu element's data source to that sheet. Columns named `section` (or
`category`), `name` (or `item`), `description`, `price`, `tags` and `available` are used
automatically; write `no` or `sold out` under `available` to show an item as sold out. Updates reach screens within a few
minutes.

**Prices from your till.** Connect **Square**, **Shopify** or **Lightspeed Retail (X-Series)**
under **Integrations → Data sources → Point of sale**, then pick it as the menu element's data
source. Under **Use it for**, choose:

- **The whole menu**: every item comes from the till, grouped by its category.
- **Prices and sold-out only, keep my items**: your own wording, order and photos stay; prices and
  sold-out come from the till. Items are matched by name. Where your board says "Large latte" and
  the till says "Latte (Large)", type the till's name or SKU in the item's **Till name or SKU**
  box.

When something sells out at the till, it shows as sold out (or disappears, if you untick **Keep
sold-out items visible**) at the next refresh. Set the data source's refresh time to a minute or
two for busy counters.

## Touch screens

In the Studio, select an element and open the **Touch** section. A tap can:

- show, hide or toggle another element, such as a pop-up panel (optionally hiding it again after
  some seconds);
- jump to another layout, a playlist or a single file;
- open a web page;
- go back.

The **Interactive directory** templates show how this works. After a jump, players return to the
schedule when nobody touches the screen for the action's **Return after** time, or the player's
**Players → (player) → Playback → Return to the schedule after** setting.

## Schedules, fallback content and screensavers

**Schedule → New schedule** plays a playlist, a layout or a single file on chosen screens, sites or
groups, between dates and times and on chosen weekdays. When schedules overlap, the higher
priority wins. A schedule can skip public holidays, or run only on them; the region is Queensland
unless you change `SIGNMASTER_HOLIDAY_REGION`.

When nothing is scheduled, a screen shows, in this order:

1. its own fallback content: **Players → (player) → Playback → Fallback content**;
2. its site's fallback: **Sites and groups → (site) → Directions → Fallback content for every
   player at this site**;
3. the server-wide fallback: **Settings → Fallback content for all players**;
4. the screensaver chosen under **Players → (player) → Playback → Screensaver**: a clock, a clock
   on your own wallpaper, wallpaper images that change every few seconds, quotes, or black.

The dashboard shows *Nothing scheduled* for a player in this state so you can spot gaps.

## Content that ends on a date

Give media or a layout an end date and screens stop showing it at that moment, even if they're
offline at the time.

- **Media:** open it in the **Media library** and set **Stop showing after**.
- **Layouts:** in the Studio, with nothing selected, set **Stop showing after** under **Stop
  showing**.
- **Schedules** already have an end date.

An expired item is skipped wherever it's used: in a playlist the next item plays, and a schedule
for it stops so the next schedule down takes over. An image or video inside a layout leaves its
space empty. Clear or change the date to bring it back.

The **Dashboard** lists what ends in the next two weeks, anything expired but still in a playlist
or schedule, and anything waiting for approval, under **Coming down soon**. The Media library and
the Studio mark items ending within two weeks, and expired ones. To get this by email or in Teams
or Slack every Monday, tick **Monday digest** on a notification channel.

## Quick search

Press **Ctrl+K** (**⌘K** on a Mac) or **Search** at the top of any page, and type part of a name.
Screens, layouts, playlists, media, schedules, sites, groups and dashboard pages all show up; use
the arrow keys and Enter, or click. You only see what your role lets you open.

## Recently deleted

Deleting media, a layout or a playlist moves it to **Recently deleted** (under **Content**) for 30
days. While it's there it's hidden everywhere and screens stop showing it, but the playlists and
schedules that use it are left alone. Press **Restore** and everything goes back to how it was.

After 30 days it's removed for good, along with any playlist entries and schedules that still use
it. Admins can press **Delete forever** to remove something sooner, or **Delete everything here**.
Editors can restore but can't delete forever.

## Conditional content: weather, data, switches and sensors

A schedule can wait for a condition: show umbrellas when it rains, hot drinks below 15°C, a
"sold out" board when stock hits zero, or a happy-hour menu while someone has it switched on.

1. Open **Content → Conditions** and click **Add a condition**. Choose what decides it:
   - **Weather**: needs a weather data source (**Integrations**). Check for rain, snow, storms,
     clear or cloudy skies, or a temperature, feels-like, wind, humidity or rain-chance level.
   - **A value in your data**: pick a data source and the value to check (the list shows what
     each value is right now), then how to compare it, such as **is less than** 5.
   - **A switch**: turn it on and off on the Conditions page, or have another system do it by
     posting to its private link. It can turn itself off after a set number of minutes.
   - **A sensor reading**: a device posts readings to its private link, and the condition is true
     while the reading passes your test, such as **is more than** 5. It can count as not true when
     readings stop.
2. Open a schedule and, under **Only play when**, choose the condition. Choose **it's not true
   that** to play only while the condition is false.
3. Give the conditional schedule a higher priority than your everyday schedule so it wins while
   the condition is true. Outside it, the everyday schedule plays.

The server checks weather and data conditions every 15 seconds, after data sources refresh, and
switches and sensors as soon as their link is used. Players get the new state straight away and
keep the last state they were sent if they go offline. Until a condition has a state, its
schedules don't play. Conditional schedules show with a striped bar on the schedule timeline;
the timeline can't know future weather, so it shows the everyday schedule underneath.

**Using a private link.** Switches and sensors get a private link when you create them. It's
shown once; **New private link** makes another and stops the old one. Anyone with the link can
change the condition, so keep it private.

```bash
curl -X POST "https://signage.example.com/api/v1/condition-hooks/smc_...?state=on&minutes=30"
```

```bash
curl -X POST "https://signage.example.com/api/v1/condition-hooks/smc_..." -H "Content-Type: application/json" -d '{"value": 4.5}'
```

Switches take `state` (`on`, `off` or `toggle`) and optionally `minutes`; sensors take `value`.
Home-automation hubs, tills, booking systems, Zapier and Power Automate can all send these.

## Show something now

To put something on screens for a short time, such as a welcome for a visitor or a flash sale, go
to **Operate → Displays**, select the screens, click **Show something now**, choose a design,
playlist or file and how long (15 minutes to 2 hours), and **Show it now**. The screens go back to
their schedule by themselves when the time is up, even if they lose their connection in between.
**Showing now** at the top of the page lists what's showing where, with **Stop now**. It also works
from the phone view. Emergency messages still cover it. With approvals turned on, only approved
content can be shown.

## Let a guest share their screen

A visitor can show their laptop on a screen without cables or an app, for example in a meeting
room. It's off on every screen until staff turn it on, and it turns itself off when the time is up.

1. Open the screen in **Players → Remote control → Guest screen sharing**, or in the phone view tap
   **Let a guest share to a screen**.
2. Choose how long (30 minutes to all day, or until you turn it off) and whether to show the code
   and a QR code in the corner of the screen. Click **Turn on screen sharing**.
3. The guest scans the QR code, or goes to `https://your-server/cast`, types the 6-digit code and
   their name, clicks **Share my screen** and picks a screen, window or tab. It appears on the
   screen within a few seconds and covers the content until they click **Stop sharing**.

While it's on you can see who is sharing, hide or show the code on the screen, **Change the code**
(this also stops whoever is sharing), or **Turn off sharing**. Emergency messages still cover a
shared screen.

Things to know:

- **The guest must be on the same network as the screen.** The picture goes straight from their
  laptop to the screen over the local network; it doesn't pass through the server or the internet.
  Guest Wi-Fi that keeps devices apart (client isolation) stops it working.
- **Browsers only allow screen sharing from an https address**, so guests need the https link to
  your server (see the HTTPS section of your install guide). Over plain http the page explains this.
- **Laptops only.** Chrome, Edge, Firefox and Safari on a laptop or desktop can share. Phones and
  tablets can't share from a web page.
- **AirPlay (experimental).** On Linux players with [UxPlay](https://github.com/FDH2/UxPlay)
  installed (`sudo apt install uxplay`), the panel offers **Also allow AirPlay**. While sharing is
  on, iPhones, iPads and Macs on the same network see the screen by name in **Screen Mirroring**.
  Anyone on that network can then mirror to it, so keep the time short. UxPlay is a separate
  open-source program and hasn't been tried with real Apple devices as part of Signmaster's tests.
  A Mac player can use the Mac's own **AirPlay Receiver** (System Settings → General → AirDrop &
  Handoff) instead; Signmaster doesn't control that setting.
- **Google Cast (Chromecast) isn't supported**: receivers need Google's certification.
- Players on Samsung, LG and BrightSign screens haven't been tested with screen sharing; the
  Windows, Linux, Mac and Android players use Chromium, which supports it.

## Emergency messages

**Emergency messages → New message**, or start from a preset (evacuation, lockdown, shelter in
place, medical, all clear).

- **Severity** sets the colours. Tick **Flash the headline** for extra attention.
- **How it appears:** full screen, or a banner along the bottom over normal content.
- **Show on:** all screens, chosen sites, groups or players.
- **Clear automatically after:** leave empty to keep it up until you clear it.

The message reaches screens within seconds over the push channel, even when content changes need
approval. Full-screen messages wake screens that are blacked out or switched off by schedule.
Click **Clear from screens** to end it.

Other systems, such as a fire panel gateway, can start a message with an API key that has the
*display control* permission (**Integrations → API keys**):

```bash
curl -X POST http://<server>:8080/api/v1/broadcasts -H "Authorization: Bearer smd_…" -H "Content-Type: application/json" -d '{"title":"Evacuate now","message":"Use the nearest exit","level":"evacuation","scope":"all","style":{"layout":"fullscreen"}}'
```

## On your phone

Open `https://your-server/m` on a phone (or tap **Phone view** at the top of the dashboard) and sign
in. It shows only the urgent things:

- How many screens are playing, and which ones are offline or have a problem. Tap a screen to
  reload its content, show its name on it, see a fresh screenshot, or restart it (admins).
- Any emergency message showing now, with **Clear from screens**.
- **Send an emergency message**: pick a ready-made message or write your own, choose every screen
  or one site, then confirm. It covers the screens straight away.
- Switches from **Conditions**, to turn on and off.
- Content waiting for approval, with **Approve** and **Reject** (admins).
- **Guest screen sharing**: which screens a guest can share to, who is sharing now, and **Let a
  guest share to a screen** (see [Let a guest share their screen](#let-a-guest-share-their-screen)).

It refreshes itself every 20 seconds and as things change. To keep it on the home screen, use
**Add to Home Screen** in Safari's share menu on iPhone, or **Install app** in Chrome's menu on
Android. Each button needs the same permission as in the dashboard, so a viewer can look but not
send messages. Use HTTPS so the phone's connection is encrypted, and two-factor sign-in for
anyone who can send emergency messages.

### Put photos and files on screens from your phone

Tap **Put photos or files on screens**, then **Take a photo or video** or **Choose files** (photos,
videos, PDFs and PowerPoint files, as many as you like). They upload while you tick the screens
they should go on. Then either:

- **Show now** for 15 minutes up to all day, after which the screens go back to their schedule; or
- **Add to the schedule** from a date, optionally until a date, on chosen days and hours.

Several files, or a PDF or presentation, play as one playlist, each picture, page or slide for the
seconds you set; videos play to the end. Everything also lands in the Media library. If uploads
need approval, **Show now** waits until they're approved; a scheduled upload plays once it is.

## Wayfinding: arrows that point the right way

Arrows on a directions screen depend on where the screen is and which way it faces. Signmaster
works them out for each screen, so one layout serves the whole building.

1. **Sites and groups → (site) → Directions.** Add each destination (reception, lifts, toilets,
   rooms) with its position in metres on a simple site plan, and its floor.
2. **Players → (player) → Directions.** Choose which way the front of the screen faces, and its
   position on the same plan. Portrait or landscape doesn't matter; the arrows adjust.
3. Use a **Directions** template, or add a **Wayfinding** element to any layout.

The site plan preview shows destinations and screens so you can check positions. If an arrow is
still wrong, for example because a corridor bends, use **Override an arrow** on that player.

## Video walls and menu-board walls

Use a screen wall when several screens should show one big picture, like the three portrait
menu boards above a fast-food counter. Each screen shows its own slice of the same layout, and
the screens change content at the same moment.

1. Pair each screen as its own player.
2. Open **Operate → Screen walls** and click **Set up a wall**.
3. Give it a name and pick an arrangement, such as **3 portrait screens in a row**, or set your
   own rows and columns. Check each screen's size (1080 × 1920 for a Full HD screen on its side).
4. If the frames between screens hide part of the picture, set **Frame gap across** (and **Frame
   gap down** for more than one row) to the number of pixels the frames cover, so lines and text
   carry straight across.
5. Click each screen in the picture and choose the player hanging in that spot. Numbers run left
   to right, top row first, as you face the wall.
6. Click **Save wall**. Each player turns to the right orientation, learns its position and joins
   the wall's sync group. A player group with the wall's name is created so you can schedule to
   the whole wall at once.
7. Click **Show screen numbers** to check: each screen shows its number for 15 seconds. If two
   are swapped, edit the wall and swap them.
8. Click **Design a layout for this wall**. The Studio opens a layout at the wall's full size
   with each screen outlined and the frame gaps shaded. Keep important text away from the gaps.
9. Schedule the layout to the wall's player group.

You can also set a single player's wall position by hand under **Players → (player) → Video
wall**, but a screen wall keeps all of the settings together and in step.

**One player, several outputs:** connect all screens to one Windows or Linux PC and start the
player with `--span`. Choose **One player, several outputs**. The layout is stretched across the
combined desktop.

## Sharing downloads between players at a site

At a site with many screens and a slow internet link, players can pass new content to each other
over the local network, so each file comes over the internet only once.

1. Open **Operate → Sites and groups**, edit the site and tick **Players here share downloads
   with each other**.
2. Windows and Linux players at the site start sharing within a minute. On Windows, the first
   time, Windows may ask whether to allow Signmaster Player on private networks: allow it (an
   administrator may need to). Other players use what they share.
3. The site's row shows how many players are sharing and how much content came over the local
   network.

Only Windows and Linux players can share and fetch from each other today; other players keep
downloading from the server. Every file is still checked against its SHA-256 before it's used,
and anything a player can't get locally comes from the server, so a switched-off or busy player
never stops an update.

**Firewall and port.** Players share on TCP port 8788. To use another port, or to stop a player
from sharing, add `"peer_port": 9000` or `"peer_sharing": false` to its `player.json`. On Windows,
an administrator can allow the port in advance:

```bash
netsh advfirewall firewall add rule name="Signmaster Player sharing" dir=in action=allow protocol=TCP localport=8788 profile=private
```

## Audio: HDMI or the audio jack

**Players → (player) → Playback → Audio output**: Device default, HDMI, Audio jack (3.5 mm),
Optical (S/PDIF), USB audio or Muted. The choices a player can actually switch to are listed for
it; see the install guide for each platform for what's possible. Background music for a layout is
an **Audio** element in the Studio. Volume is on the player's **Settings** tab, and can be changed at once from **Remote control**.

## QR codes

**QR codes** makes codes for a web address, Wi-Fi login, contact card, email, phone call, SMS or
plain text. Choose colours (keep them dark on light for reliable scanning), download as PNG or
SVG, or **Save to media library** to use it in layouts. In the Studio, the **QR code** element
makes codes directly and updates them when you change the text.

### Codes that count scans

To see how many people scan a code, go to **QR codes**, press **Add a link** under **Codes that
count scans**, give it a name and the web address it should open. You get a short link on your
server (`/q/` and seven letters) and a code for it. Each scan adds one to today's count and sends
the phone straight on. The list shows scans today, this week, in the last 30 days and in all, with
a bar for each of the last 30 days (point at one to see its number).

- **Change where it goes** with **Edit**, without reprinting the code. Turn it off there too; the
  code then shows a "not in use" page.
- **In the Studio**, select a QR code element and choose the link under **Count scans with**.
- Phones must be able to reach the server, so if it's on the internet under its own name, set
  **This server's address** under **Notifications → Links in messages** before making codes. Codes
  made before then keep the old address.
- Days follow the server's time zone. A phone that opens the same link again within a few seconds
  counts once, and phones sharing one public Wi-Fi address can occasionally be counted as one, so
  treat the numbers as a close guide rather than exact.

## Integrations

Add data sources under **Integrations → Data sources**, then pick them in Studio elements. Each
source's form says what it needs. See [Third-party services](THIRD_PARTY.md) for which services
need accounts, app approval or payment.

## Health and alerts

The dashboard and **Monitoring wall** show each player's state: Playing, Nothing scheduled,
Blacked out, Display off, or Offline. Players report problems on their own, and alerts clear
when the problem goes away:

- storage nearly full, or downloads failing;
- video dropping frames or stalling, or playback failing;
- high memory use;
- no heartbeat (offline).

Open a player to see details, its log, and a live screenshot (**Remote control → Screenshot**).
Alert limits are under **Settings → Player health alerts**. Alerts are also sent as events to
webhooks (**Integrations → Webhooks**) and to MQTT when `SIGNMASTER_MQTT_URL` is set.

## Notifications

Under **Notifications**, choose **Add a channel** and pick where messages go:

- **Email.** Fill in **Email server** on the same page first (Microsoft 365: `smtp.office365.com`
  port 587; Google Workspace: `smtp.gmail.com` port 587 with an app password).
- **Microsoft Teams.** In the Teams channel, open the **…** menu → **Workflows** → **Post to a
  channel when a webhook request is received**, and paste the address it gives you.
- **Slack.** Add the **Incoming Webhooks** app to the channel and paste its webhook URL.
- **Text message.** Enter your Twilio account SID, auth token and sending number, and the mobile
  numbers to text. Twilio charges for each message.

Then tick what the channel should hear about:

- a screen offline for at least the number of minutes you choose, with a second message when it's
  back;
- player health alerts;
- emergency messages;
- failed content updates;
- a daily summary at the hour you choose (it also lists anything stopping in the next day and
  how many items are waiting for approval);
- a Monday digest, at the same hour: what stops showing in the coming week, what stopped last week
  but is still in a playlist or schedule, and what's waiting for approval. It isn't sent when
  there's nothing to report.

Channels can be limited to the screens at particular sites. **Send a test** checks the set-up,
and **Recent messages** shows what was sent and any failures. Set **This server's address** so
messages link back to the dashboard.

## Signing in safely

**Two-factor sign-in.** Under **Settings → Your account**, choose **Set up two-factor sign-in**,
scan the QR code with an authenticator app on your phone and type the code it shows. Save the ten
recovery codes somewhere safe: each one gets you in once if you lose your phone. From then on,
SIGNMASTER asks for a code after your password. If someone loses both their phone and their
recovery codes, an administrator can choose **Reset two-factor** on the **People** page.

To make it compulsory, an administrator picks **Required for administrators** or **Required for
everyone** under **Settings → Sign-in security**. People who haven't set it up are taken through
it the next time they sign in.

Authenticator apps that work include Microsoft Authenticator, Google Authenticator, Apple's
Passwords app (iOS 18 and macOS 15 or later) and 1Password.

**Passkeys.** Under **Settings → Your account → Passkeys**, choose **Add a passkey on this
device**. Your device asks for your fingerprint, face or PIN (Touch ID, Face ID, Windows Hello, an
Android phone, or a security key) and remembers the passkey; on Apple devices and with Google
Password Manager it's synced to your other devices. Next time, choose **Sign in with a passkey** on
the sign-in page: no username, password or code needed. Because the device checks it's you, a
passkey counts as two-factor sign-in, including when two-factor sign-in is required. You can add
several (one per device, say), rename them and remove them. Passkeys need the dashboard on an
https address (or `localhost`), and work only at the address they were made on: one made at
`https://signage.example.com` doesn't work at `http://192.168.1.20:8080`.

**Sign in with another account.** Administrators can add buttons to the sign-in page for
Microsoft 365, Google, Apple, Okta or any other OpenID Connect provider, as many as you need, under
**Settings → Sign-in security → Add a sign-in provider**. Pick the provider and follow the steps
shown; each one uses the **redirect address** shown there.

- **Microsoft:** Entra admin centre → App registrations → New registration, platform **Web**.
  Create a client secret under Certificates & secrets. The issuer URL is
  `https://login.microsoftonline.com/<your tenant ID>/v2.0`.
- **Google:** Google Cloud console → APIs & Services → Credentials → OAuth client ID, type **Web
  application**. The issuer URL is `https://accounts.google.com`. This allows any Google account
  unless you set **Allowed email domains**.
- **Apple:** needs a paid Apple Developer Program membership. In Certificates, Identifiers &
  Profiles, make a **Services ID** with Sign in with Apple turned on, add your server's domain and
  the redirect address, then make a **key** with Sign in with Apple and download its `.p8` file.
  Enter the Services ID, your Team ID, the key's ID and the `.p8` file. Apple only works with an
  https address on a real domain name, not `localhost` or an IP address. People can hide their email
  from you, in which case Apple gives a private relay address, so match those people by adding
  them after their first sign-in rather than by email.
- **Others** (Okta, Authentik, Keycloak, Auth0…): the issuer URL, client ID and client secret from
  your provider.

For each provider you can limit sign-in to your email domains, and let SIGNMASTER create an account
(as a viewer or editor) the first time someone signs in. Otherwise add people on the **People** page
with the same email address they use with the provider. One person can sign in with more than one
provider: each is remembered after the first sign-in, even if their email address changes later.
People who sign in this way skip SIGNMASTER's own code step, because their provider is expected to
do it.

The server must be reachable at the address in the redirect URL from people's browsers (not from
the provider). Behind a reverse proxy, set **Public address of this server**.

## Adding people

Under **Administer → People**, choose **Invite by email**. Enter their email address, pick their
role and the sites they work at, and untick anything they shouldn't use. They get an email with
their username (their email address) and a random temporary password. When they first sign in they
must choose their own password before they can do anything else. The temporary password stops
working after 7 days; **Resend invite** sends a new one and stops the old one at once.

The email needs the email server set up under **Notifications → Email server**. Until it is, the
temporary password is shown to you once, to pass on yourself.

Roles:

- **Super admin**: everything at every site, and the only role that can add, change or remove
  admins and other super admins. Whoever sets up the server is a super admin, and when you
  update, every existing admin becomes a super admin so nobody loses access. The last active
  super admin can't be removed or demoted.
- **Admin**: everything at the sites they're given, including server settings and integrations.
  An admin sees only those sites' screens and content, manages the site admins, editors and
  viewers there, and can't add admins or change their own access.
- **Site admin**: runs their own sites: content, schedules, screens, approvals, and the people
  at those sites. A site admin only sees and adds people at their own sites, can't make anyone an
  admin, and can't give anyone something that's turned off for themselves.
- **Editor**: content, schedules, publishing and what screens show.
- **Viewer**: can look but not change anything.

**What they can use** turns parts off for one person whatever their role allows: uploading media,
editing designs and playlists, schedules, show now and emergency messages, publishing, approvals,
setting up screens, managing people, reports, and any optional feature that's switched on. What's
turned off disappears from their dashboard and the server refuses it too.

## Backups

The server makes a backup every 24 hours and keeps the last 14 (change with
`SIGNMASTER_AUTO_BACKUP_HOURS` and `SIGNMASTER_BACKUP_RETENTION`). Make one now, download it, or
restore one under **System → Backups**. Backups can be encrypted with a password.

## Setting up a screen on the spot

Installers can set a screen up from the screen itself, without the dashboard.

- **Open the setup panel:** press **Ctrl+Alt+S** on a keyboard, or tap the same corner of the screen
  five times within three seconds.
- **PIN:** a paired screen asks for its setup PIN first. Until you set one, it's the last four
  characters of the player's ID (shown on the pairing screen and under **Players**), in capitals.
  Change it, or lock the panel completely, from **Players → (screen) → Screen setup**.
- **What you can set:**
  - orientation: landscape, portrait, and both upside down, for screens mounted the other way up;
  - sizing: fit, fill, stretch, or custom scale and position;
  - a safe area for screens whose edges are hidden by a frame;
  - text size and the output resolution;
  - which server profile to use, and whether to start with the computer.
- **Test pattern:** shows the edges, the centre and the safe area, so you can check the picture
  lines up before you leave.

Settings made on the screen survive restarts and are reported back to the dashboard. From
**Screen setup** an admin can also:

- **Lock** the screen, so the panel can't change anything.
- **Push** settings to it. A push applies even when the screen is locked.

## Two servers for one screen

Under **Settings → Server profiles**, add a profile with a primary and a secondary server address.
Make it the default, or choose it per site or per screen.

- **If the primary stops answering**, screens carry on through the secondary. They try the primary
  again every five minutes and move back when it answers.
- **Both servers must share the same database and media**, for example two machines using one
  PostgreSQL database and one shared media folder, or a cloud server as the backup.
- **Each screen's current server** is shown under **Players → (screen) → Screen setup**.

## Starting with the computer

Players start when the computer or media player starts, and pick up their content again after a
restart or power cut. To turn this off for one screen, use its setup panel or **Screen setup** in
the dashboard.

- **Windows and macOS:** this uses the login item.
- **Linux:** this uses an autostart entry.
- **Android:** this uses the boot receiver.

After a software update, Android players always restart.

## Blank screens now

On the **Emergency messages** page, **Blank screens** turns chosen screens (or every screen) black
within seconds, above every schedule, for wrong content on air or a take-down request.

- **No setup needed:** it's always available to people who can control displays, with no feature
  to turn on.
- **Emergency messages** still show on top.
- **To end it,** clear it from **On screens now**.
- **The reason** is kept in the audit log.

## Optional features

Under **Settings → Advanced**, an admin can turn on features for particular kinds of venue. Each
one is off until turned on.

- **Turning one off** hides its pages and stops it changing what screens play, but keeps its data.
- **With a feature off,** manifests and screens are exactly as they would be without it.

### Venue Event Mode

**Venue events** in the menu. For conference centres, hotels, universities and offices.

- **Rooms and levels:** the rooms people book, grouped by level.
- **Bookings:** the client, an optional event name and logo, the room, the date and times.
  - Times are local to the site and can run past midnight.
  - A booking shows on screens a set time before it starts (30 minutes unless changed) and
    disappears when it ends. Drafts and cancelled bookings never show.
- **Screens:** make a player a **room door screen** (today's bookings for one room) or a
  **wayfinding screen** (every current event, with an arrow pointing the way). Long lists page
  through by themselves.
- **Wayfinding routes:** for each wayfinding screen, the arrow to each room, written as a person
  standing in front of the screen sees it. If you rotate a screen, arrows still point the right way
  in the room. Routes can be exported and imported as CSV.
- **Backgrounds, Preview and Settings:** choose backgrounds, preview any screen at its real size and
  rotation, and set the default timings.

Screens keep showing today's bookings while offline.

### Advertiser rules

**Advertiser rules** in the menu.

- **Advertisers and categories:** set who each advert belongs to, its category (cola, banks, cars),
  and optionally the share of the loop it was sold.
  - Adverts in the same category never play back to back, including where the loop starts again.
  - Short adverts are repeated through the loop to reach their share.
  - Shuffled playlists are left alone.
- **Check a loop:** shows a playlist in the order screens will play it, the share each advertiser
  gets, and any promise that can't be met.
- **Bookings:** book a share of airtime on chosen screens for a date range. A booking that would
  take any screen over 100% on any day is refused, with the days that clash.
- **Schedule from a sentence:** type, for example, "Show Summer menu on Foyer TV weekdays 7am to
  11am until 31 March". You see what was understood and anything that wasn't. Nothing is saved
  until you press **Create this schedule**.

### Content rules by place and time

**Content rules** in the menu.

- **Place and time rules:** stop content flagged as alcohol, gambling, age 18+, political or
  tobacco from playing at sites with a tag (for example `near_school`) during hours and days you
  choose.
  - Give a site its tags under **Sites**.
  - Screens check the rule against their own clock, so it holds offline too.
- **Layout checks:** lists text with too little contrast, text too small to read, text outside the
  safe area near the edges, and fast flashing animations.
- **Where content came from:** each media file's fingerprint, who uploaded it, and any recorded
  source and whether it was made with AI.

### Extra reliability

The **Reliability** panel under **Settings**.

- **Startup spread:** after a power cut, screens that already have content keep playing it and
  wait a fixed, per-screen delay (up to the time you set) before downloading. A whole site doesn't
  hit the server at once.
- **Fallback after no contact:** after a set number of hours without reaching any server, screens
  stop trusting their cached schedule and show their fallback content. Emergency messages still
  show.
- **Burn-in protection:** the picture moves by a few pixels, one pixel at a time, every few minutes.
- **Roll back failing content:** if a newly downloaded version causes repeated playback errors
  straight after it starts, the screen goes back to the previous version and reports why. It stays
  on the previous version until the content changes again.
- **Spare screens:** tick **This is a spare** in a player's playback options. If a screen at the
  same site is offline for five minutes, the spare shows that screen's content until it returns.
- **Grouped outage alerts:** when several screens at one site go offline together, you get one
  "possible outage" alert instead of one per screen.
- **Remote hands:** a one-time link for someone on site (a cleaner, a store manager) to see what a
  screen should be showing and report back.

### Analytics and proof of play

**Insights** in the menu.

- **Proof of play:** each finished day's plays are sealed into a chain of fingerprints every hour.
  - **Check** shows whether any sealed play has since been changed or deleted, and on which day.
  - A receipt for a single play can be checked on its own.
- **Unusual days:** daily plays, QR scans or people counted, with days well above or below normal
  marked.
- **Cost and return:** total cost of ownership, return and months to pay back.
- **Airtime suggestions** (with **Learn from results** on): suggested shares from plays and
  recorded results, within a floor and cap. Suggestions only.
- **Audience** (with **Audience sensors** on): people counts and dwell time per hour.
  - Counts only: no images, faces or identities are stored.
  - Counts are deleted after 90 days.
  - **Add simulated counts** makes test data, and such data is labelled as simulated wherever it's
    shown.

### Live polls

**Live polls** in the menu (with **Interactive extras** on).

- People vote from their phones at the poll's link, one vote per phone (a phone can change its
  vote).
- Results are at the poll's `results.json` link. Show them on screen with a web page or data
  widget.

### Requests and photo wall

**Requests** in the menu.

- **Staff requests:** staff send content change requests and see their own requests. Approvers see
  them all and mark them done.
- **Photo wall:** an approver can make a photo-wall link for a site. The public send photos
  (JPEG or PNG) from their phones. A photo can't play anywhere until someone approves it here.

### Phone handoff

Part of **Interactive** (turn on **Polls and interaction**). **Phone handoff** in the menu.

1. In the Studio, add a **QR code** element and set its data to `{handoff}`.
2. For each layout or media file, add a title, a short text and an optional link under **Details for content**.
3. Set the server's public address under **Settings**, so phones can reach the server.

A person scanning the code sees, on their phone, what that screen is showing at that moment. When
the content has no details, the screen's own text is shown. Scans are counted per day; nobody is
identified. **Make a new link** stops codes that were printed or photographed.

### Queues and call staff

**Queues and staff calls** in the menu.

- **Queues:** make a queue and put its phone link in a QR code. People take a number on their phone
  and watch their place; the page updates by itself. One number per phone. Staff press **Call next**.
- **Showing the queue on screens:** each queue is a data source called "Queue: name", with the
  fields `serving`, `next`, `waiting` and `recent`. Use a data value widget; screens update as soon as
  someone is called.
- **Call staff:** give a touch element the action **Call staff**, or turn on voice or swipes (below).
  The call appears at the top of this page and goes to alert channels with **Call staff** ticked
  under **Notifications**. Pressing again within a minute is the same call.

### Voice and swipe control

Turn on **Voice and gesture control**, then set each screen in its playback options.

- **Swipes:** left for the next item in a playlist, right to go back, up to call staff.
- **Voice:** "next", "back", "start over" and "help" (which calls staff). It needs a microphone and a
  player whose browser has speech recognition, such as Chrome on Windows, Android or ChromeOS.
  Phrases are matched on the player.

Synchronised video walls ignore next and back, so their screens stay in step.

### Floor plan

**Floor plan** in the menu (turn on **Digital twin**). Choose a site, give the plan's size in metres
and, optionally, an image of the floor plan. Press **Place** next to a screen, then click where it is.
Each screen shows whether it's online, what it's showing and which way it faces; click one for its
last screenshot. Positions are the same ones wayfinding arrows use.

### Alert routing

**Alert routing** in the menu, for admins. Each rule says which alerts (screen offline, health,
emergency messages, failed content, call staff), at which sites, at which hours and days, go to which
channels.

- When a rule matches an alert, only that rule's channels get it, even channels that didn't tick
  that alert.
- When no rule matches, each channel's own choices apply as before.
- Hours and days use each site's own time zone.

**Try it** shows who would hear about an alert right now, without sending anything.

### Change history

**Change history** in the menu. From when this feature is turned on, every save of a playlist,
layout, schedule, screen's settings or the server settings keeps a version: who saved it and when.

- **What changed** and **Compare with now** list each field that differs.
- **Restore** saves an old version again through the normal save, so checks and approvals apply. A
  restore is itself a new version that you can undo.

### Theme and ambient mode

**Theme and ambient** in the menu.

- **Theme colours:** six brand colours (primary, secondary, accent, background, text, muted), with a
  different set per site if you like. In the Studio each colour picker shows theme swatches. A
  colour chosen from a swatch follows the theme, so changing the theme recolours every layout using
  it. Layouts keep working if the feature is turned off later: they use the last saved colours.
- **Ambient mode:** calm content shown dimmed at quiet times, chosen by hours, days and optionally a
  condition (for example a sensor saying nobody is nearby). Screens check the hours on their own
  clock, so it works offline. Emergency messages, **Show this now**, display off and someone using a
  touch screen always come first. A screen can have its own ambient settings.

### Beacon-triggered content

**Beacons** in the menu. When a Bluetooth beacon (a staff badge, a member card, a tagged trolley)
comes close to a screen, the screen shows chosen content for a few minutes.

- Each rule has the beacon's ID, how close it must be (signal strength), the content, how long it
  shows and how long to wait before it can show again.
- It never replaces content a person chose with **Show this now**.
- Sightings come from a separate scanner (a Raspberry Pi, an ESP32 or a gateway) with an API key.
  **Try it without hardware** simulates a sighting. Real scanners have not been tested; see
  [Hardware and drivers](HARDWARE_DRIVERS.md).

### Several languages

1. In the Studio, a text element gets **Add language** under **Text**. Type a language code such as
   `fr` and the translation.
2. Set a screen's language in its playback options.

Text with a translation in that language is shown in it; everything else stays as written.

### Lighting, sound and building links

The **Building systems** panel under **Settings**.

- **Building events** (a lift out of service, a fire panel test) can turn a switch condition on or
  off, so schedules react.
  - Systems send these to `POST /api/v1/venue-systems/building-event` with an API key from
    **Integrations → API keys**.
- **Lighting cues** can be sent over Art-Net. See [Hardware and drivers](HARDWARE_DRIVERS.md) for
  what is simulated and what talks to real equipment.
