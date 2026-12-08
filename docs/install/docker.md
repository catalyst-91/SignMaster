# Run the server with Docker

Works on any Linux host with Docker Engine 24 or later, and on Docker Desktop. The image holds
the server, dashboard and player in one container, with ffmpeg included.

## Start it

```bash
docker run -d --name signmaster --restart unless-stopped -p 8080:8080 -p 8089:8089/udp -v signmaster-data:/data -e SIGNMASTER_TIMEZONE=Australia/Brisbane ghcr.io/catalyst-91/signmaster:latest
```

Open `http://<host-ip>:8080` and create the administrator account.

Port 8089/udp lets screens find the server on the local network. It only works with host or
bridged networking on the same subnet; on Docker Desktop, enter the server address on screens
instead.

## Docker Compose

The repository includes [docker-compose.yml](../../docker-compose.yml). It builds the image from
source:

```bash
docker compose up -d
```

To use the published image instead, replace the `build:` section with
`image: ghcr.io/catalyst-91/signmaster:latest`.

### PostgreSQL

SQLite is fine for most installs, up to a few hundred screens. For PostgreSQL, uncomment the
`db` service in `docker-compose.yml` and set:

```
SIGNMASTER_DATABASE_URL=postgresql+psycopg://signmaster:change-me@db/signmaster
```

Change the password in both places.

## Data and backups

Everything lives in the `/data` volume: database, media, generated thumbnails and backups.
Automatic backups run every 24 hours by default into `/data/backups`.

Make one now:

```bash
docker exec signmaster signmaster backup
```

Copy backups off the host:

```bash
docker cp signmaster:/data/backups ./signmaster-backups
```

## Upgrade

**System → Updates** in the dashboard tells you when a new release is out. A container cannot
replace its own image, so upgrade it like this (or let a tool such as Watchtower do it):

```bash
docker pull ghcr.io/catalyst-91/signmaster:latest && docker rm -f signmaster
```

Then run the same `docker run` command again. The database is updated on start.

## Commands

```bash
docker exec signmaster signmaster doctor
```

Also `reset-password <user>`, `create-admin`, `verify-backup <file>`, `export-config`, `version`.

## NAS or offsite hosting

To host on a Synology, QNAP, Unraid or TrueNAS box, or anywhere offsite with screens connecting
over the internet, use the ready-made setup in `packaging/nas`. See [NAS and cloud hosting](nas.md).

## HTTPS

Put a reverse proxy in front (Caddy, Traefik or nginx) and forward WebSocket upgrades for
`/api/v1/ws` and `/api/v1/device/ws`. Set `SIGNMASTER_SECURE_COOKIES=true` once the dashboard is
only reached over HTTPS. Set `SIGNMASTER_TRUSTED_PROXIES` to the proxy's address (for example
`'["172.18.0.0/16"]'`) so the server sees real client addresses, and `SIGNMASTER_PUBLIC_URL` to the
HTTPS address so the dashboard hands it out for pairing.
