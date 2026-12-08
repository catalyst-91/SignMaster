# Run the server on a NAS or offsite Docker host (cloud hosting)

Host SIGNMASTER on a Synology, QNAP, Unraid or TrueNAS box (or any Docker host at another site) and
run screens anywhere: other venues, event sites, homes. Screens and the dashboard reach the server
through a public HTTPS address; the local network still works on `http://<nas-ip>:8080`.

Everything you need is in [`packaging/nas`](../../packaging/nas):

| File | What it is |
|---|---|
| `docker-compose.yml` | The server plus an optional Cloudflare Tunnel or Caddy container |
| `.env.example` | Settings to copy into `.env` |
| `Caddyfile` | Reverse proxy settings for the Caddy option |

The image is published for `linux/amd64` and `linux/arm64`, so Intel/AMD and ARM NAS models both work.

## 1. Pick a way in from the internet

| | Cloudflare Tunnel (recommended) | Caddy with HTTPS |
|---|---|---|
| Router changes | None: the NAS dials out to Cloudflare | Forward ports 80 and 443 to the NAS |
| Needs | A domain on Cloudflare (free plan is fine) | A domain or DDNS name pointing at your public IP |
| Upload limit | 100 MB per file on Cloudflare Free/Pro: upload bigger videos from the local address | Up to the server limit (8 GB) |
| Works behind CGNAT / 4G | Yes | No |

Both pass WebSockets through, which players need for instant updates and emergency messages.

## 2. Prepare the NAS

1. Install Docker: **Container Manager** (Synology DSM 7.2+), **Container Station** (QNAP), the
   Docker service (Unraid), or Apps/Docker (TrueNAS SCALE).
2. Make a folder, for example `/volume1/docker/signmaster`, and copy the three files from
   `packaging/nas` into it. Copy `.env.example` to `.env`.
3. Make a `data` folder inside it. The container runs as uid 10001, so either:
   - over SSH: `sudo chown -R 10001 /volume1/docker/signmaster/data`, or
   - set `SIGNMASTER_USER` in `.env` to your NAS user and group (`id` over SSH shows them,
     Synology is often `1026:100`).

## 3. Fill in `.env`

```
COMPOSE_PROFILES=tunnel                       # or caddy, or empty for local only
PUBLIC_URL=https://signs.example.com          # the address screens will use
SIGNMASTER_DATA=/volume1/docker/signmaster/data
TUNNEL_TOKEN=eyJh...                          # tunnel option
DOMAIN=signs.example.com                      # caddy option
```

**Cloudflare Tunnel:** in Cloudflare Zero Trust go to *Networks → Tunnels → Create a tunnel*,
choose *Cloudflared* and copy the token. Add a public hostname (for example `signs.example.com`)
with service `http://signmaster:8080`.

**Caddy:** point a DNS A record for `DOMAIN` at your public IP and forward ports 80 and 443 on the
router to the NAS. Synology DSM uses 80/443 itself; set `CADDY_HTTP_PORT=8081` and
`CADDY_HTTPS_PORT=8443` in `.env` and forward the router's 80→8081 and 443→8443.

## 4. Start it

Over SSH in that folder:

```bash
docker compose up -d          # COMPOSE_PROFILES in .env picks tunnel or caddy
```

Or in Container Manager: *Project → Create*, choose the folder, and it uses the existing
`docker-compose.yml` and `.env`.

Open `PUBLIC_URL` (or `http://<nas-ip>:8080`) and create the administrator account.
**System** in the dashboard should show *Hosting: Cloud / offsite* and your public address.

## 5. Connect screens from anywhere

LAN discovery is turned off in this setup, because offsite screens cannot hear it. Instead:

- **Pairing code:** on the screen enter the public address (for example
  `https://signs.example.com`), then type the code it shows into **Players → Pair a player**.
- **Browser screens:** open `https://signs.example.com/player`.
- **Many screens:** create an enrolment key under **Integrations → Bulk provisioning**. The address it
  hands out is your public address. Bake both into packages with
  `node platforms/package.mjs <platform> --server https://signs.example.com --key <key>`.

Screens keep playing from their local copy if the internet drops, and catch up when it returns.

## What cloud mode changes

Setting `PUBLIC_URL` (environment variable `SIGNMASTER_PUBLIC_URL`) puts the server in cloud mode:

- The dashboard shows and hands out the public address for pairing and enrolment keys.
- `SIGNMASTER_TRUSTED_PROXIES` (set in the compose file to the project's own Docker network) lets
  the tunnel or Caddy pass on the real visitor address and HTTPS, so the audit log, login rate
  limits and lockouts see real addresses.
- Session cookies are marked *Secure* on HTTPS requests, while plain `http://<nas-ip>:8080` logins
  on the local network keep working.

## Backups and updates

- Everything is in the data folder. Back it up offsite with Hyper Backup (Synology), HBS 3 (QNAP)
  or your usual tool; SIGNMASTER's own nightly backups land in `data/backups`.
- To update: `docker compose pull && docker compose up -d`, or *Project → Action → Build* in
  Container Manager. **System → Updates** tells you when a release is out. Pin a version with
  `SIGNMASTER_VERSION=1.0.0` in `.env` if you prefer to update by hand.

## Security checklist

- Use a long administrator password; logins are rate limited and lock out after repeated failures.
- With the tunnel option, nothing on the NAS is exposed except through Cloudflare. You can add a
  Cloudflare Access policy for the dashboard, but leave `/player`, `/api/v1/device/*`,
  `/api/v1/pairing/*` and `/api/v1/system/info` open so screens can connect.
- Do not forward port 8080 on the router; it is plain HTTP.
