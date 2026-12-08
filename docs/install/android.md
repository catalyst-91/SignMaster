# Android player

For Android 7.0 or later: signage boxes, Android TV and Google TV devices, tablets, and displays
with Android built in, including Philips Professional Displays with an Android SoC.

> Releases include a signed `signmaster-player.apk` for direct installs and a signed
> `signmaster-player.aab` for Google Play, once the signing secrets are set in the repository (see
> [Android release signing](../store/android-signing.md)). Until then, CI produces a debug APK.
> To publish on Google Play, follow [Publishing on Google Play](../store/google-play.md).

## Install

1. Download [signmaster-player.apk](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player.apk).
2. Install it in one of these ways:
   - **USB stick:** copy the APK, open it with the device's file manager, and allow installs from
     that app when asked.
   - **ADB:** turn on developer options and USB or network debugging, then run
     `adb install signmaster-player.apk`.
   - **MDM:** upload the APK to your device management system as a private app.
3. Open **Signmaster Player**. Press **Find on network** or type the server address, then enter
   the pairing code under **Players → Pair a player** in the dashboard.

The player starts again by itself after a power cut or restart.

## Philips Professional Displays (Android SoC)

1. Open the admin menu: on the remote, press **Home** then **1 8 8 8**.
2. **Source settings → Custom app**: choose **Signmaster Player** so it starts at power on.
3. Optional: **Settings → Apps → Signmaster Player** → allow display over other apps.
4. Set **Power-on source** (or **Boot source**) to **Custom app**.

Menu names differ between Philips platforms and firmware versions; look for *Custom app* or *Boot
on source*.

## Allow screen off and remote reboot

Android only lets an app turn the screen off or reboot the device in these cases.

**Screen off:** make Signmaster a device admin in **Settings → Security → Device admin apps**.
Screen on works without this.

**Reboot:** Signmaster must be the *device owner*. This is only possible on a freshly reset device
with no Google account added. Install the APK, then run:

```bash
adb shell dpm set-device-owner io.signmaster.player/.AdminReceiver
```

If the command fails with *already has accounts*, remove the accounts or factory reset the device.
Without device-owner mode, the dashboard shows the reboot command as unsupported for that player.

## Audio

Android doesn't let an ordinary app choose between HDMI and the headphone jack: the system picks
the connected output. Under **Players → (player) → Playback → Audio output**, **Muted** works and
volume works; the other choices follow the device. Many signage boxes have an audio output setting
in their own system menu.

## Video files

Android devices differ in which codecs they decode in hardware. H.264 up to 1080p plays almost
everywhere. Use H.265/HEVC or 4K only on devices you have tested; the dashboard shows dropped-frame
and stalled-playback alerts on devices that struggle.

## Updates

The APK from the Releases page updates itself from the server overnight. When the player is the
device owner the update is silent; otherwise Android asks once on screen to allow installs from
the app, then to confirm the update. The Google Play version is updated by Play. See
[Automatic updates](../UPDATES.md).

The project builds two variants: `direct` (the APK on the Releases page, which can install its own
updates) and `play` (the Play bundle, without the install-packages permission Play restricts).

## Build and sign your own APK

You need the Android SDK and JDK 17.

```bash
node platforms/package.mjs android --server http://192.168.1.20:8080 --key sme_…
```

```bash
export SIGNMASTER_KEYSTORE=$PWD/signmaster-upload.jks SIGNMASTER_KEYSTORE_PASSWORD='…'
```

```bash
cd platforms/android && gradle assembleDirectRelease bundlePlayRelease
```

`--server` and `--key` are optional; with them, players join without anyone touching them. See
[Android release signing](../store/android-signing.md) for making a key.

## Troubleshooting

- **The screen sleeps.** The player keeps the screen on while it runs. If the device still sleeps,
  turn off its own sleep timer in Android settings or the display's menu.
- **Find on network finds nothing.** Some Wi-Fi networks block broadcast traffic. Type the address.
- **Reset:** **Settings → Apps → Signmaster Player → Storage → Clear data**.
