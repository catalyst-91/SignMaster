# macOS player

Turns a Mac (a Mac mini behind a screen is ideal) into a full-screen signage player. It runs in
kiosk mode, starts when you sign in, and keeps playing from its own storage when the network drops.
There are separate downloads for Apple silicon (M1 and later) and Intel Macs. macOS 11 Big Sur or
later is needed.

> **Status:** on every change, the Apple silicon build is made on GitHub's Mac machines, its
> signature is checked and it's started to make sure it keeps running. The Intel build is made by
> the release workflow but hasn't been started yet. Neither has been tried on a real Mac driving a
> screen, so please report anything that doesn't work.

## Install

1. Download the disk image for your Mac:
   [Apple silicon](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-mac-arm64.dmg)
   or [Intel](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-mac-x64.dmg).
   Not sure? Apple menu → **About This Mac**: "Chip: Apple M…" means Apple silicon.
2. Open it and drag **Signmaster Player** to **Applications**. Run it from Applications, not from the
   disk image, or it can't update itself.
3. The player isn't signed by Apple yet, so the first time macOS says it can't check it. Click
   **Done** (or **Cancel**), then open **System Settings → Privacy & Security**, scroll down and
   click **Open Anyway** next to Signmaster Player, and confirm. You only do this once. (On macOS 14
   and earlier you can also Control-click the app and choose **Open**.)
4. The player opens full screen and asks for the server. Click **Find on network**, or type the
   address, for example `http://192.168.1.20:8080`.
5. The screen shows a pairing code. In the dashboard, go to **Players → Pair a player**, enter the
   code, and choose a name, site and groups.

macOS may ask to allow incoming network connections (needed only for sharing downloads between
players at a site) and, the first time you restart the Mac from the dashboard, to let the player
control System Events. Allow both.

## Set it up for unattended use

- **Start automatically:** the player adds itself to **System Settings → General → Login Items**.
- **Sign in automatically:** **System Settings → Users & Groups → Automatically log in as**. (This
  isn't available while FileVault is on.)
- **Stop sleep and screen blanking:** the player keeps the display awake while it runs. Also set
  **System Settings → Energy** (or **Battery → Options** on a laptop) to prevent automatic sleeping,
  and turn on **Start up automatically after a power failure** on a Mac mini.
- **Notifications:** turn on a Focus mode that allows nothing, so banners don't cover content.
- **Software updates:** in **System Settings → General → Software Update → Automatic updates**,
  leave security responses on but install macOS updates yourself outside opening times.

Press **Cmd+Shift+Q** to quit the kiosk window. To test in a normal window, run
`"/Applications/Signmaster Player.app/Contents/MacOS/Signmaster Player" --windowed` in Terminal.

## Provision many Macs without typing

Put a file at `/Library/Application Support/Signmaster/player.json`:

```json
{ "server": "http://192.168.1.20:8080", "enrollment_key": "sme_…" }
```

With an enrolment key from **Integrations → Bulk provisioning**, players join automatically. A
device-management tool (such as Jamf or Intune) can place the file and the app.

## Updates

The player updates itself like the Windows and Linux players: the server sends the new version
in the update window, the player checks its SHA-256 against the release's `SHA256SUMS.txt`,
unpacks it beside the old app, swaps them over and starts again. It must be in a folder the
signed-in user can write to, such as **Applications** for an admin account. If it can't update, the
Players page says why.

## Several screens from one Mac

Arrange the displays in **System Settings → Displays**, then start the player with `--span` or set
`"span_displays": true` in `player.json`. Turn off **Displays have separate Spaces** in **Desktop &
Dock** so one window can cover them all.

## Audio and screen power

The player plays through the Mac's current sound output: choose it in **System Settings → Sound**.
Mute and volume work from the dashboard. **Display off** puts the display to sleep and **display on**
wakes it; TVs that ignore the signal show black instead. A Mac can't send HDMI-CEC commands, so it
can't turn a TV fully off.
