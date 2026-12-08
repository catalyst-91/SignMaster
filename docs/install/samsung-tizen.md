# Samsung displays (Tizen)

For Samsung Smart Signage displays with Tizen 4.0 or later (SSSP 6 and newer), such as the QB, QM,
QH and OM series. Consumer Samsung TVs aren't supported.

> The `.wgt` package from the releases page is **unsigned**. Samsung displays only install
> widgets signed with a Samsung certificate, so you need to sign it once, as below.

You can also skip the package entirely: many Samsung signage displays have a built-in **URL
Launcher** that can open `http://<server>:8080/player` directly. That's the quickest way to try
Signmaster, though without the native features (screen power, screenshots, audio routing).

## Sign the package

1. Install [Tizen Studio](https://developer.tizen.org/development/tizen-studio/download) with the
   **Samsung Certificate Extension**.
2. In **Tools → Certificate Manager**, create a **Samsung** certificate profile. Choose the
   *Public* privilege level, and add the DUIDs of your displays (shown in the display's menu
   under **Support → Contact Samsung**).
3. Sign the package:

```bash
tizen package -t wgt -s <profile-name> -- signmaster-player.wgt
```

To build the package from source instead, with your server and enrolment key built in:

```bash
node platforms/package.mjs tizen --server http://192.168.1.20:8080 --key sme_…
```

## Install

**From a USB stick:**

1. Make a folder named `wgt` on the stick and copy the signed `signmaster-player.wgt` into it.
2. Insert the stick. The display offers to install the app; accept.

**From a web server (URL Launcher):**

1. Put the signed `.wgt` and an `sssp_config.xml` next to each other on any web server.
2. On the display: **Menu → System → Play via → URL Launcher**, then **URL Launcher Settings →
   Install Web App** and enter the folder URL.

Then open the app. Enter the server address (or press **Find on network**) and pair it under
**Players → Pair a player**.

## What works

| Feature | How |
|---|---|
| Screen off and on | `b2bapis` panel mute |
| Screenshot | `b2bapis` capture |
| Reboot | `b2bapis` reboot |
| Audio output | Mute and volume; Samsung selects HDMI or line out in the display menu |
| Offline playback | Media cached in the app's storage |

None of this has been tested on a Samsung display yet. Please report problems as GitHub issues.
