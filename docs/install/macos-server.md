# macOS server

Runs the Signmaster server on a Mac (a Mac mini works well), as a background service that starts
when the Mac starts, even before anyone signs in. Apple silicon and Intel, macOS 12 Monterey or
later.

> **Status:** the install script is run automatically on GitHub's Apple silicon Macs: it installs,
> answers, creates an administrator, survives a service restart, updates in place and uninstalls.
> It hasn't been run on an Intel Mac or used day to day on a real Mac yet.

## Install

1. Install [Homebrew](https://brew.sh) if you don't have it (it also installs Apple's command-line
   tools).
2. Download [signmaster-server-macos.tar.gz](https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-server-macos.tar.gz)
   and double-click it to extract it.
3. Open **Terminal**, go to the folder and run the installer as yourself (not with `sudo`):

   ```bash
   cd ~/Downloads/signmaster
   ```

   ```bash
   ./packaging/macos/install-macos.sh
   ```

   It installs Python 3.12, ffmpeg, poppler and LibreOffice (for PowerPoint uploads) with Homebrew, asks for your password, creates a
   hidden `_signmaster` account to run the server, and starts it.
4. Open the address it prints, for example `http://192.168.1.20:8080`, to create the administrator.
   If macOS asks whether Python may accept incoming network connections, choose **Allow**.

| What | Where |
|---|---|
| Program (one folder per version) | `/usr/local/signmaster` |
| Database, media and backups | `/usr/local/var/signmaster` |
| Log | `/usr/local/var/signmaster/server.log` |
| Service | `/Library/LaunchDaemons/io.signmaster.server.plist` |

Use another port with `SIGNMASTER_PORT=8090 ./packaging/macos/install-macos.sh`.

## Keep it running

- **System Settings → Energy** (or **Battery → Options**): prevent automatic sleeping when the
  display is off, and turn on **Start up automatically after a power failure**.
- Give the Mac a fixed address (a DHCP reservation on your router) so screens can always find it.
- Back up `/usr/local/var/signmaster`, or use **System → Backup and restore** in the dashboard.

## Updates

The dashboard tells admins when a new version is out, but on macOS the server doesn't install it
by itself yet. Download the new `signmaster-server-macos.tar.gz`, extract it and run
`./packaging/macos/install-macos.sh` again. Your data and settings are kept, the database is
upgraded, and the previous version stays in `/usr/local/signmaster/venvs` in case you need it.

## Manage the service

```bash
sudo launchctl kickstart -k system/io.signmaster.server
```

```bash
tail -f /usr/local/var/signmaster/server.log
```

To remove the service (your data stays in `/usr/local/var/signmaster`):

```bash
./packaging/macos/install-macos.sh --uninstall
```
