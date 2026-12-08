# BrightSign players

For BrightSign players with BrightSignOS 8.5 or later (Series 4 and Series 5, such as the XD,
XT, HD and LS models).

## Prepare the SD card

1. Download [signmaster-brightsign.zip](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-brightsign.zip).
2. Format a microSD card as exFAT or FAT32 and extract the zip to the root of the card. You should
   see `autorun.brs` and a `player` folder at the top level.
3. Put the card in the player and power it on.
4. The screen asks for the server. Connect a USB keyboard to type the address, or build a card
   with the address already in it:

```bash
node platforms/package.mjs brightsign --server http://192.168.1.20:8080 --key sme_…
```

Then copy the contents of `platforms/brightsign/build` to the card. With an enrolment key from
**Integrations → Bulk provisioning**, the player joins without a pairing code.

## Video mode

The player starts in `auto` mode, using the resolution the screen asks for. To force a mode, set
the `videomode` value in the `signmaster` registry section, for example from the BrightSign
diagnostic web server: `1920x1080x60p` or `3840x2160x60p`.

## Audio: HDMI, analogue or S/PDIF

Choose the output under **Players → (player) → Playback → Audio output**. The player saves the
choice and restarts its HTML page with the new output (HDMI, analogue jack, or S/PDIF on models
that have it). Playback pauses for a second while that happens.

## What works

| Feature | How |
|---|---|
| Screen off and on | Video output power |
| Screenshot | `roHtmlWidget` capture |
| Reboot | `RebootSystem()` |
| Audio output | HDMI, analogue, S/PDIF, mute |
| Offline playback | Media cached on the SD card |

Not yet tested on a BrightSign player. Please report problems as GitHub issues.

## Troubleshooting

- Nothing happens at power on: check `autorun.brs` is at the root of the card, not inside a folder.
- Enable the diagnostic web server in BrightSign settings to see the log and registry.
