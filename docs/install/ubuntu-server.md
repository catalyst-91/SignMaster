# Install the server on Ubuntu

For Ubuntu 22.04 or 24.04 on a PC, a virtual machine or a Raspberry Pi 4/5 running 64-bit
Ubuntu. Signmaster runs as a systemd service under its own `signmaster` user. If you prefer
containers, see [Docker](docker.md).

## Install from a release

```bash
curl -LO https://github.com/catalyst-91/SignMaster/releases/latest/download/signmaster-server-linux.tar.gz
```

```bash
tar xzf signmaster-server-linux.tar.gz && cd signmaster
```

```bash
sudo ./packaging/linux/install-ubuntu.sh
```

The script installs Python, ffmpeg, poppler and LibreOffice Impress (for PowerPoint uploads), creates the `signmaster` user, installs the
server into `/opt/signmaster`, prepares the database, and starts the service. If `ufw` is active,
it opens TCP 8080 and UDP 8089.

When it finishes, it prints the address. Open it in a browser and create the administrator
account.

## Install from a source checkout

The same script works from a clone of this repository. It then builds the dashboard and player,
which needs Node.js 18 or later. Ubuntu 22.04's own Node.js is too old, so install Node 20 LTS
from [nodejs.org](https://nodejs.org) first, or use the release archive.

## Where things are kept

| What | Where |
|---|---|
| Program | `/opt/signmaster` |
| Database, media, backups | `/var/lib/signmaster` |
| Settings | `/etc/signmaster/signmaster.env` |
| Service | `/etc/systemd/system/signmaster.service` |
| Logs | `journalctl -u signmaster` |

## Change a setting

Edit `/etc/signmaster/signmaster.env`, then restart:

```bash
sudo systemctl restart signmaster
```

Settings use the `SIGNMASTER_` prefix, for example `SIGNMASTER_PORT=8080`,
`SIGNMASTER_TIMEZONE=Australia/Brisbane`, `SIGNMASTER_HOLIDAY_REGION=AU-QLD`,
`SIGNMASTER_MAX_UPLOAD_MB=8192`, `SIGNMASTER_AUTO_BACKUP_HOURS=24`.

## HTTPS

Either put Signmaster behind a reverse proxy such as Caddy or nginx, or give it a certificate
directly:

```
SIGNMASTER_TLS_CERT=/etc/signmaster/cert.pem
SIGNMASTER_TLS_KEY=/etc/signmaster/key.pem
SIGNMASTER_SECURE_COOKIES=true
```

The files must be readable by the `signmaster` user. With a reverse proxy, forward WebSocket
upgrades on `/api/v1/device/ws` and `/api/v1/ws`, and set `SIGNMASTER_TRUSTED_PROXIES=127.0.0.1`
(or the proxy's address) so SIGNMASTER sees each visitor's real address.

## Command line

Run commands as the service user so they use the right data folder:

```bash
sudo -u signmaster env SIGNMASTER_DATA_DIR=/var/lib/signmaster /opt/signmaster/venv/bin/signmaster doctor
```

Other commands: `backup`, `verify-backup <file>`, `restore <file>`, `reset-password <user>`,
`create-admin`, `export-config`, `migrate`, `version`. Stop the service before `restore`.

## Upgrade

The server updates itself overnight through the `signmaster-update` service, and switches back
automatically if the new version does not start; see [Automatic updates](../UPDATES.md).
**System → Updates** shows the state and installs straight away. To upgrade by hand, download and
extract the newer release, then run the install script again. Your data in
`/var/lib/signmaster` and settings in `/etc/signmaster` stay. Take a backup first.

## Uninstall

```bash
sudo systemctl disable --now signmaster && sudo rm -rf /opt/signmaster /etc/systemd/system/signmaster.service
```

Remove `/var/lib/signmaster` and `/etc/signmaster` only if you don't want to keep your content.

## Troubleshooting

- `systemctl status signmaster` and `journalctl -u signmaster -n 100` show why it stopped.
- `curl http://localhost:8080/healthz` should return `{"status":"ok",…}`.
- Screens can't find the server automatically: UDP 8089 is blocked, or the screens are on another
  subnet. Enter the address on the screen instead.
