# Install the server on Windows

Runs on Windows 10 or 11 (64-bit) and Windows Server 2019 or later. The installer sets up
Signmaster as a Windows service that starts with the PC, so nobody needs to stay signed in.

## Before you start

- A PC that stays on and has a fixed IP address, or a DHCP reservation on your router.
- 4 GB of RAM and enough free disk for your media. Video takes the most space.
- An administrator account on the PC.

## Install

1. Download [SIGNMASTER-Server-Setup.exe](https://github.com/catalyst-91/SignMaster/releases/latest/download/SIGNMASTER-Server-Setup.exe).
2. Run it. The installer isn't code-signed yet, so Windows SmartScreen may warn you. Choose
   **More info → Run anyway**.
3. Enter the port. Keep **8080** unless another program already uses it.
4. Create the administrator account. The password needs at least 10 characters, with upper and
   lower case letters and a number.
5. Finish. The dashboard opens at `http://localhost:8080`.

The installer:

- installs the service **SIGNMASTER**;
- opens TCP 8080 and UDP 8089 in Windows Firewall for Domain and Private networks only;
- adds **SIGNMASTER Server Manager** to the Start menu.

To upload PowerPoint files, also install [LibreOffice](https://www.libreoffice.org/download/)
in its default folder, then restart the **SIGNMASTER** service. The server finds it there by
itself. Without it, save presentations as PDF; PDFs work straight away.

## Find the address for your screens

Open **SIGNMASTER Server Manager**. It lists the PC's addresses, for example
`http://192.168.1.20:8080`. Screens use this address to connect.

If the PC's network is set to **Public**, Windows blocks the ports. Change it to **Private** under
**Settings → Network & internet → Properties**, or add the firewall rules for the Public profile
yourself.

## Where things are kept

| What | Where |
|---|---|
| Program | `C:\Program Files\SIGNMASTER` |
| Database, media, backups | `C:\ProgramData\SIGNMASTER` |
| Settings | `C:\ProgramData\SIGNMASTER\signmaster.env` |
| Logs | `C:\ProgramData\SIGNMASTER\logs` |

Data in `C:\ProgramData\SIGNMASTER` is kept when you upgrade or uninstall.

## Change a setting

Edit `C:\ProgramData\SIGNMASTER\signmaster.env`, then click **Restart** in Server Manager.
For example:

```
SIGNMASTER_PORT=8080
SIGNMASTER_TIMEZONE=Australia/Brisbane
SIGNMASTER_HOLIDAY_REGION=AU-QLD
SIGNMASTER_AUTO_BACKUP_HOURS=24
SIGNMASTER_BACKUP_RETENTION=14
```

For HTTPS, add `SIGNMASTER_TLS_CERT` and `SIGNMASTER_TLS_KEY` with the paths to a certificate and
key in PEM format, and set `SIGNMASTER_SECURE_COOKIES=true`.

## Upgrade

The server updates itself overnight (02:00 to 05:00 by default) when a new release is out, after
taking a backup; see [Automatic updates](../UPDATES.md). **System → Updates** shows the state,
installs straight away, or switches to "only tell me". To upgrade by hand, run the newer `SIGNMASTER-Server-Setup.exe`. It stops the service, replaces the program, updates
the database and starts the service again. Your content and settings stay. Take a backup first
from **System → Backups** in the dashboard.

## Command line

Open an administrator Command Prompt in `C:\Program Files\SIGNMASTER`:

```bat
signmaster.exe doctor
```

| Command | What it does |
|---|---|
| `signmaster.exe doctor` | Checks the database, storage, ffmpeg and ports |
| `signmaster.exe backup` | Makes a backup now |
| `signmaster.exe restore <file>` | Restores a backup (stop the service first) |
| `signmaster.exe reset-password <user>` | Sets a new password for a user |
| `signmaster.exe create-admin` | Creates another administrator |
| `signmaster.exe version` | Shows the version |

## Uninstall

**Settings → Apps → SIGNMASTER Server → Uninstall**. This removes the service and firewall rules.
Delete `C:\ProgramData\SIGNMASTER` too if you don't want to keep your content.

## Troubleshooting

- **The dashboard doesn't open.** Check that the service is running: **Server Manager**, or
  `sc query SIGNMASTER`. Look at the newest file in `C:\ProgramData\SIGNMASTER\logs`.
- **Screens can't connect but the dashboard works on the server.** Firewall or network profile;
  see above. Test from another PC with `http://<server-ip>:8080/healthz`.
- **Forgotten password.** Run `signmaster.exe reset-password admin`.
