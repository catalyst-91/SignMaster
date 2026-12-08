# LG displays (webOS Signage)

For LG signage displays with webOS Signage 4.0 or later. Consumer LG TVs aren't supported.

There are two ways to run Signmaster on an LG display.

## Option 1: open the player URL (quickest)

LG displays can show a web page full screen. On the display, open **Settings → General → Server
settings** (or **SI Server Settings**), or use the built-in **HTML / URL** source, and enter
`http://<server>:8080/player`. Native features (screen power, screenshots) aren't available this
way.

## Option 2: install the app

1. Download [signmaster-webos-app.zip](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-webos-app.zip)
   and extract it.
2. Package it as an IPK with the
   [webOS CLI](https://webostv.developer.lge.com/develop/tools/cli-installation):

```bash
ares-package signmaster-webos-app
```

3. Install the IPK:
   - **USB:** copy the IPK into a folder named `application` on a USB stick. On the display, open
     the **Installer** (or **Local contents**) menu and install from USB.
   - **Developer mode:** `ares-install --device <display> io.signmaster.player_0.1.0_all.ipk`.
4. Set the display to start the app at power on (**Settings → General → Signage setup → Boot
   source** or similar, depending on the model).
5. Open the app, enter the server address and pair it under **Players → Pair a player**.

To build the folder from source, with your server and enrolment key built in:

```bash
node platforms/package.mjs webos --server http://192.168.1.20:8080 --key sme_…
```

## What works

| Feature | How |
|---|---|
| Screen off and on | SCAP power API |
| Screenshot | SCAP capture |
| Reboot | SCAP reboot |
| Audio output | Mute and volume; the output is set in the display menu |
| Offline playback | Media cached in the app's storage |

The packaged player has been tested in Chromium from `file://`, which is how webOS loads it. It
has not been tested on an LG display yet.
