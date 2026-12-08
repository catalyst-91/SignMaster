# Windows player

Turns a Windows 10 or 11 PC, a mini PC or a stick PC into a full-screen signage player. It starts
with Windows, runs in kiosk mode, and keeps playing from its own storage when the network drops.

## Install

1. Download [SignmasterPlayer-Setup.exe](https://github.com/catalyst-91/SignMaster/releases/latest/download/SignmasterPlayer-Setup.exe)
   and run it. The installer isn't code-signed yet, so SmartScreen may warn: **More info → Run
   anyway**.
2. The player opens full screen and asks for the server. Click **Find on network** to search the
   local network, or type the address, for example `http://192.168.1.20:8080`.
3. The screen shows a pairing code. In the dashboard, go to **Players → Pair a player**, enter the
   code, and choose a name, site and groups.

Content starts within a few seconds.

## Set it up for unattended use

- **Start automatically:** create a shortcut to the player in
  `shell:startup` (press Win+R and type `shell:startup`), or use a Windows assigned-access kiosk
  account.
- **Sign in automatically:** run `netplwiz` and untick *Users must enter a user name and
  password*, or use your organisation's auto-logon policy.
- **Stop sleep and screen blanking:** **Settings → System → Power** → never turn off the screen
  and never sleep. Signmaster controls the screen itself on its schedule.
- **Windows Update:** set active hours to cover opening times so restarts happen overnight.

Press **Ctrl+Shift+Q** to quit the kiosk window. Run the player with `--windowed` for a normal
window while testing.

## Provision many PCs without typing

Put a file at `C:\ProgramData\SIGNMASTER\player.json`:

```json
{ "server": "http://192.168.1.20:8080", "enrollment_key": "sme_…" }
```

With an enrolment key from **Integrations → Bulk provisioning**, players join automatically with
the site, groups and settings in the key, so you don't need to enter pairing codes. The
`SIGNMASTER_SERVER` and `SIGNMASTER_ENROLLMENT_KEY` environment variables work as well.

## Several screens from one PC (video wall)

Connect the screens, arrange them in **Settings → System → Display**, then start the player with
`--span`, or set `"span_displays": true` in `player.json`. The window covers every display. In
the dashboard, set the player's wall layout under **Players → (player) → Video wall**.

## Audio

Choose the output under **Players → (player) → Playback → Audio output**. On Windows, the player
follows the default output device: set it in **Settings → System → Sound**. Mute and volume work
from the dashboard.

## Screen power

Display off and on use the Windows monitor power signal, so most monitors go to standby. TVs that
ignore it stay on and show black. HDMI-CEC from Windows needs a USB-CEC adapter and isn't
supported yet.

## Updates

The player updates itself from the server overnight when a new release is out: it runs the new
installer silently and restarts. The installer is per-user, so no administrator prompt appears.
See [Automatic updates](../UPDATES.md).

## Troubleshooting

- **"Cannot reach server":** test `http://<server>:8080/healthz` in Edge on the same PC. Check the
  server's firewall.
- **Find on network finds nothing:** UDP 8089 is blocked, or the PC is on another subnet. Type
  the address.
- **Reset the player:** delete `%APPDATA%\Signmaster Player`, then start it again to pair afresh.
