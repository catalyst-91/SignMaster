# Publishing the Android player on Google Play

Listing the app needs your own Google Play developer account, so these steps are yours. Everything
Play asks for is prepared below.

## 1. Developer account

1. Register at [play.google.com/console](https://play.google.com/console) and pay the one-off
   registration fee.
2. Choose **Organisation** if you have a D-U-N-S number for your business, otherwise **Personal**.
   Google verifies your identity, which can take a few days.
3. New **personal** accounts must run a closed test with at least 12 testers for 14 days before
   they can publish to everyone. Organisation accounts don't have this rule. Check the current
   requirement in Play Console, as it has changed before.

## 2. Create the app

**Create app** → name *Signmaster Player*, type **App**, **Free**, then accept the declarations.

## 3. Upload the signed bundle

1. Add the signing secrets to GitHub ([android-signing.md](android-signing.md)) and run the
   **Players** workflow, or push a release tag.
2. Download `signmaster-player.aab` from the workflow run or the release.
3. In Play Console: **Test and release → Testing → Internal testing → Create new release**. Accept
   **Play App Signing** (Google keeps the app signing key; yours is the upload key), upload the
   `.aab`, and roll out to internal testers first.

## 4. Store listing

**Grow users → Store presence → Main store listing**:

| Field | Value |
|---|---|
| App name (30 characters) | Signmaster Player |
| Short description (80) | Turn any Android screen into a signage display for your own Signmaster server. |
| App icon | [play-icon-512.png](play-icon-512.png) |
| Feature graphic | [play-feature-graphic.png](play-feature-graphic.png) |
| Phone screenshots | At least 2: use `docs/screenshots/output-menu.jpg`, `output-countdown.jpg` and a photo or capture of the pairing screen |
| TV screenshots (if offering Android TV) | 1920×1080 captures from a TV device |
| Category | Business |
| Contact email | An address you're happy to publish |
| Website | https://github.com/catalyst-91/SignMaster |

**Full description (up to 4000 characters):**

> Signmaster Player turns an Android TV box, signage stick, tablet or Android-powered display into
> a full-screen digital sign, managed from a Signmaster server that you host yourself.
>
> • Pair in seconds: the screen shows a code, enter it in your Signmaster dashboard.
> • Plays images, video, layouts designed in the Signmaster Studio, menus, countdowns, weather,
>   news, calendars, social feeds, YouTube, Google Slides and web pages.
> • Keeps playing when the network drops: content is stored on the device.
> • Starts automatically after a power cut or restart.
> • Emergency messages appear on screen within seconds.
> • Reports its health to your dashboard: storage, playback problems and screenshots on request.
> • Screen on/off scheduling and remote reboot on managed devices.
>
> Requires a Signmaster server (free and open source) on your own PC, Ubuntu machine or Docker
> host. Get it at github.com/catalyst-91/SignMaster.

## 5. App content declarations

**Policy and programmes → App content**:

| Declaration | Answer |
|---|---|
| Privacy policy | Link to `PRIVACY.md` on GitHub: https://github.com/catalyst-91/SignMaster/blob/main/docs/PRIVACY.md |
| App access | All functionality needs a Signmaster server. Give reviewers a test server address and explain they can enter it and pair, or provide an enrolment key so it pairs itself |
| Ads | No ads |
| Content rating | Complete the questionnaire: utility app, no user-generated content shown to the public by the developer, no violence. Expect *Everyone* |
| Target audience | 18 and over (it's a business tool) |
| News app | No |
| Data safety | See below |
| Device admin | The app declares a device admin receiver used only to turn the screen off on a schedule (`force-lock`). Explain this if asked |

### Data safety answers

Data goes only to the server the device's owner configured, but Google counts any data leaving the
device, so declare it:

| Question | Answer |
|---|---|
| Does the app collect or share user data? | Yes, collects |
| Is data encrypted in transit? | Only when the server uses HTTPS, so answer **No** unless you require HTTPS |
| Can users request deletion? | Yes, through the organisation running the server (explain in the policy) |
| Data types | **Device or other IDs** (app-generated device ID, serial number) and **App info and performance** (diagnostics, crash logs). On-demand screenshots show the display, not personal photos: describe them under diagnostics |
| Purpose | App functionality |
| Shared with third parties? | No |
| Collection optional? | Required for the app to work |

## 6. Android TV (optional)

The app supports TV launchers and has a TV banner. Google reviews TV apps separately for TV
quality. If the review raises problems, publish for phones and tablets first: **Advanced
settings → Form factors** → leave Android TV off. Signage boxes still install it.

The app can also be set as the device's home screen, which suits dedicated signage but which
reviewers sometimes question. Explain it's for single-purpose kiosk displays.

## 7. Release

When internal testing looks good: **Production → Create new release** → reuse the bundle →
**Send for review**. First reviews usually take a few days.
