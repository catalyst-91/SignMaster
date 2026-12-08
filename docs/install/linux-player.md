# Linux and Raspberry Pi player

For Ubuntu, Debian and Raspberry Pi OS (64-bit) on a PC, mini PC or Raspberry Pi 4 or 5. The Pi 3
and 32-bit systems aren't supported.

## Download

| Computer | AppImage | Debian package |
|---|---|---|
| PC (x86-64) | [signmaster-player-linux-x86_64.AppImage](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-x86_64.AppImage) | [signmaster-player-linux-amd64.deb](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-amd64.deb) |
| Raspberry Pi 4/5 (arm64) | [signmaster-player-linux-arm64.AppImage](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-arm64.AppImage) | [signmaster-player-linux-arm64.deb](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-player-linux-arm64.deb) |

## Install with the Debian package

```bash
sudo apt install ./signmaster-player-linux-arm64.deb
```

Use the `amd64` file on a PC. Then start **Signmaster Player** from the menu, or run
`signmaster-player`.

## Pair

The player opens full screen. Click **Find on network** or type the server address, then enter
the pairing code under **Players → Pair a player** in the dashboard.

## Start on boot (Raspberry Pi OS desktop)

Make the Pi log in to the desktop automatically: `sudo raspi-config` → **System Options → Boot /
Auto Login → Desktop Autologin**. Then add an autostart entry:

```bash
mkdir -p ~/.config/autostart && cp /usr/share/applications/signmaster-player.desktop ~/.config/autostart/
```

Turn off screen blanking in `raspi-config` → **Display Options → Screen Blanking → No**.

## Provision without typing

Create `/etc/signmaster/player.json`:

```json
{ "server": "http://192.168.1.20:8080", "enrollment_key": "sme_…" }
```

Make the key under **Integrations → Bulk provisioning**. Players with a key join on their own.

## Audio: HDMI or headphone jack

Choose **HDMI**, **Audio jack (3.5 mm)**, **Optical (S/PDIF)**, **USB audio** or **Muted** under
**Players → (player) → Playback → Audio output**. The player switches the PulseAudio or PipeWire
output with `pactl`, so `pulseaudio-utils` (or `pipewire-pulse`) must be installed; it is on
Raspberry Pi OS desktop and Ubuntu desktop. With two HDMI ports, the first one found is used.

## Screen power

The player tries these in order to turn the screen off and on:

1. `cec-client` (package `cec-utils`): HDMI-CEC standby and power on, for TVs. Best choice on a Pi.
2. `wlr-randr`: Wayland desktops, including Raspberry Pi OS Bookworm.
3. `xset dpms`: X11 desktops.
4. `vcgencmd display_power`: older Raspberry Pi OS.

```bash
sudo apt install cec-utils
```

## Video wall from one computer

Start with `--span`, or set `"span_displays": true` in `player.json`, so the window covers every
connected display. A Pi 5 can drive two 4K screens; a Pi 4 copes with two 1080p screens.

## Reboot from the dashboard

The **Reboot** command runs `systemctl reboot` as the user running the player. Desktop systems
allow this for the user signed in at the screen. If it is refused (common on minimal installs and
over SSH-only sessions), allow it with a polkit rule for that user, or reboot from your own
management tools instead.

## Updates

The AppImage updates itself from the server overnight: it replaces the AppImage file and restarts.
A `.deb` install does not; update it with `sudo apt install ./signmaster-player-linux-<arch>.deb`
from the new release. See [Automatic updates](../UPDATES.md).

## Troubleshooting

- Run `signmaster-player --windowed` from a terminal to see errors.
- Hardware video decoding on a Pi works best with H.264 at 1080p. 4K HEVC can drop frames on a
  Pi 4; the dashboard shows dropped-frame alerts if that happens.
- Reset: delete `"~/.config/Signmaster Player"` and start again.
