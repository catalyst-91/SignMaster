# Getting a Samsung certificate for the Tizen player

Samsung signage displays only install apps signed with a Samsung certificate, and the certificate
is issued to your own Samsung account. It is free, but it can't be created for you.

## What you need

- A Samsung account ([account.samsung.com](https://account.samsung.com)).
- A Windows, macOS or Linux PC for Tizen Studio.
- The DUID of each display. On the display: **Menu → Support → Contact Samsung** (or **About this
  display**). It's a 14-character code.

## Steps

1. Install [Tizen Studio](https://developer.tizen.org/development/tizen-studio/download).
2. Open **Package Manager** → **Extension SDK** → install **Samsung Certificate Extension**
   (and the **TV Extensions** for your Tizen version).
3. Open **Tools → Certificate Manager** → **+** → **Samsung**.
4. Device type: **TV**. Create a new author certificate (choose a name and a password you'll
   keep), then sign in with your Samsung account when asked.
5. Create a distributor certificate. Privilege level **Public**. Add every display's DUID; you
   can add more later by renewing the distributor certificate.
6. Name the profile, for example `signmaster`.

## Sign the player

```bash
tizen package -t wgt -s signmaster -- signmaster-player.wgt
```

`tizen` is in `tizen-studio/tools/ide/bin`. The signed file replaces the unsigned one; install it
as described in [the Samsung install guide](../install/samsung-tizen.md).

## Partner privileges (screen power, screenshots, reboot)

The player uses Samsung's B2B control API (`b2bapis.b2bcontrol`) for screen on/off, screenshots
and reboot. Samsung treats this as a **partner-level** privilege. With a *Public* distributor
certificate the app installs and plays content, but those calls may be refused; the dashboard
then shows them as unsupported for that display.

For partner level, apply to Samsung's Smart Signage partner programme (through Samsung's
Seller Office or your Samsung Display Solutions contact). Once approved, create the distributor
certificate with **Partner** privilege level and sign again.

## Many displays

A distributor certificate lists specific DUIDs. For large rollouts, Samsung partners can get a
certificate without a DUID list, or distribute through Samsung's MagicINFO or Remote Management
tools. Ask Samsung which applies to your contract.

## Keep safe

Back up `tizen-studio-data/keystore` (the `.p12` certificate files and their passwords). Updates
must be signed with the same author certificate.
