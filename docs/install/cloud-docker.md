# Run SIGNMASTER in the cloud and connect players over the internet

This guide runs the SIGNMASTER server as a Docker container on a cloud server, gives it an HTTPS
address, and connects players at other sites to it over their ordinary internet connection.

```
  Remote site A                          Cloud server
  ┌────────────┐   HTTPS (443, out)   ┌──────────────────────────────┐
  │ Player     │ ───────────────────▶ │ Caddy  ──▶  SIGNMASTER       │
  │ Player     │                      │ (HTTPS)     (port 8080,       │
  └────────────┘                      │              not public)     │
  Remote site B                       └──────────────────────────────┘
  ┌────────────┐                                   ▲
  │ Player     │ ──────────────────────────────────┘
  └────────────┘          You, in a browser: https://signage.example.com
```

Players only make outgoing HTTPS connections to the server. The sites need no open ports, port
forwarding, fixed IP address or VPN.

Using **Oracle Cloud**? Follow [Run SIGNMASTER on Oracle Cloud](oracle-cloud.md) first: it covers
Oracle's free Ampere instances and its two firewalls, then sends you back here.

## What you need

- A Linux cloud server with a public IP address. Any provider works (AWS Lightsail, DigitalOcean,
  Hetzner, Azure, Vultr, Linode and so on). 2 vCPU, 2 GB RAM and 40 GB disk is enough for a few
  hundred screens; add disk if you upload a lot of video.
- A domain name you can add DNS records to, for example `signage.example.com`.
- Docker with the Compose plugin on the server.

## 1. Create the server and install Docker

Create an Ubuntu 24.04 (or Debian 12) server, then sign in with SSH and install Docker:

```bash
curl -fsSL https://get.docker.com | sudo sh
```

```bash
sudo usermod -aG docker $USER && newgrp docker
```

## 2. Point your domain at the server

At your DNS provider, add an **A record** for `signage.example.com` with the server's public IPv4
address (and an **AAAA record** if it has IPv6). Wait until it resolves:

```bash
getent hosts signage.example.com
```

The certificate can't be issued until this returns the server's address.

## 3. Open the firewall

Allow these inbound ports in the provider's firewall (security group) and on the server:

| Port | Why |
| --- | --- |
| 22/tcp | SSH, ideally limited to your own IP address |
| 80/tcp | Certificate issuing and redirect to HTTPS |
| 443/tcp and 443/udp | The dashboard and players |

Do **not** open 8080 (the server is only reached through Caddy) or 8089/udp (network discovery only
works on a local network, not over the internet).

On Ubuntu with `ufw`:

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443 && sudo ufw enable
```

## 4. Start SIGNMASTER with HTTPS

The repository has a ready-made setup in
[`packaging/docker/cloud/`](../../packaging/docker/cloud/): a Compose file that runs SIGNMASTER and
[Caddy](https://caddyserver.com), which gets and renews a Let's Encrypt certificate on its own.

```bash
mkdir -p ~/signmaster && cd ~/signmaster
```

```bash
base=https://raw.githubusercontent.com/catalyst-91/signmaster/main/packaging/docker/cloud
curl -fsSLO $base/docker-compose.yml && curl -fsSLO $base/Caddyfile && curl -fsSL $base/.env.example -o .env
```

Edit `.env` and set your domain and time zone:

```ini
SIGNMASTER_DOMAIN=signage.example.com
SIGNMASTER_TIMEZONE=Australia/Brisbane
```

Start it:

```bash
docker compose up -d
```

```bash
docker compose logs -f caddy
```

When the log shows `certificate obtained successfully`, press Ctrl+C. If `docker compose up` says
the image is denied or unauthorised, the image's package on GitHub is still private: make it public
under the repository's **Packages → signmaster → Package settings → Change visibility**, or run
`docker login ghcr.io` first.

What the files do:

- `docker-compose.yml` runs `ghcr.io/catalyst-91/signmaster:latest` with its data in the
  `signmaster-data` volume, sets `SIGNMASTER_SECURE_COOKIES=true` (sign-in cookies only travel over
  HTTPS) and `SIGNMASTER_TRUSTED_PROXIES` (so rate limits and the audit log see each visitor's real
  address rather than Caddy's), and publishes only Caddy's ports 80 and 443.
- `Caddyfile` sends everything for your domain to the SIGNMASTER container. Caddy passes WebSocket
  connections (`/api/v1/ws` for the dashboard and `/api/v1/device/ws` for players) through without
  extra settings, and has no upload size limit, so large videos upload normally.

Using nginx or Traefik instead? Proxy to port 8080, set `X-Forwarded-For`, forward the `Upgrade`
and `Connection` headers for WebSockets, raise the upload limit (nginx: `client_max_body_size 2g;`) and the read timeout
(`proxy_read_timeout 1h;`) so player connections aren't cut off.

## 5. Create the administrator account

Open `https://signage.example.com` and create the administrator account. Do this straight away:
until an account exists, anyone who finds the address could create it.

Then, in the dashboard:

- **Settings**: check the time zone.
- **Users**: give each person their own account. You can limit a user to particular sites.
- **Sites and groups**: add one site per remote location, so screens and schedules can be
  grouped by site.

## 6. Connect players at the remote sites

Each site only needs internet access that allows outgoing HTTPS (port 443) to your domain. Most
business and home connections allow this; if a site has a strict firewall or web filter, ask its IT
team to allow `signage.example.com` on port 443, including WebSockets.

There are two ways to connect a player.

### One at a time: type the address and pair

1. Install the player app on the screen (see the guides below).
2. On first start it asks for the server address. Enter `https://signage.example.com` (no port
   number) and choose **Connect**. *Find on network* won't find a cloud server; type the address.
3. The screen shows a pairing code. In the dashboard open **Players → Pair a player**, type the
   code, and give the screen a name, site and group.

Browser-based players can also be pointed straight at the server, for example
`https://signage.example.com/player/` in a kiosk browser, or add `?server=https://signage.example.com`
to the player's start address.

### Many at once: enrolment keys

An enrolment key lets players pair themselves, with no codes to type at the screen.

1. In the dashboard open **Integrations → Bulk provisioning** and choose **Create enrolment key**. Pick the
   site and groups the new screens should join, how many screens may use it and when it expires.
   You can also upload a CSV of serial numbers so each screen gets its own name.
2. Copy the server address and key that appear. The key is shown only once.
3. Give both to each player before it starts:

| Player | How to provision it |
| --- | --- |
| Windows (Electron) | Create `C:\ProgramData\SIGNMASTER\player.json` |
| Linux (Electron) | Create `/etc/signmaster/player.json` |
| Android, Samsung Tizen, LG webOS, BrightSign | Build a package with the address and key inside it (below) |
| Any Electron player | Or set `SIGNMASTER_SERVER` and `SIGNMASTER_ENROLLMENT_KEY` environment variables |

`player.json` looks like this:

```json
{ "server": "https://signage.example.com", "enrollment_key": "sme_paste_the_key_here" }
```

To build pre-configured packages, run this from a copy of the repository on your own computer
(Node.js 20 or later):

```bash
node platforms/package.mjs android --server https://signage.example.com --key sme_paste_the_key_here
```

Use `tizen`, `webos` or `brightsign` in place of `android` for those screens. Install the result as
described in the platform guide. The screen appears in **Players** on its first start, already in
the right site and groups.

Delete the enrolment key when you've finished setting up the site, so it can't enrol more screens.

### Platform guides

[Windows player](windows-player.md) · [Linux player](linux-player.md) · [Android](android.md) ·
[Samsung Tizen](samsung-tizen.md) · [LG webOS](lg-webos.md) · [BrightSign](brightsign.md) ·
[Browser player](browser-player.md)

## 7. Check the screens

In **Players**, each player shows as online with its last check-in. Players check in every 30
seconds and are marked offline after 90 seconds without contact.

Players download their content and keep it, so a screen carries on playing its schedule if the
site's internet drops, and catches up when it comes back. Proof-of-play records are kept on the
player and uploaded later. A player that's offline when you publish changes gets them when it
reconnects.

### Bandwidth

Each file downloads once per player, then only changes are fetched. To keep site traffic down:

- Export video at the screen's resolution (1080p for most screens) with a sensible bitrate
  (8–10 Mbit/s for 1080p is plenty for signage).
- Publish large changes outside business hours if a site has a slow or metered connection.
- Player app updates download during the update window (02:00–05:00 by default, in
  **System → Updates**).

## 8. Backups

The `signmaster-data` volume holds the database, uploaded media and backups. A backup stays on the
same server unless you copy it somewhere else, so copy it off the server regularly.

Make a backup now, including media:

```bash
docker compose exec signmaster signmaster backup --media
```

Backups are saved in `/data/backups` inside the container. Copy them to your computer, or to object
storage with a scheduled job:

```bash
docker compose cp signmaster:/data/backups ./signmaster-backups
```

Also turn on your cloud provider's disk snapshots for the server. The server also makes an automatic backup every
24 hours (without media); see **System → Backups** in the dashboard.

## 9. Updates

**System → Updates** tells you when a new release is out. A container can't replace its own image,
so update it from the server:

```bash
cd ~/signmaster && docker compose pull && docker compose up -d
```

The database is updated when the new version starts. Players connected to the server update
themselves during the update window when **Players** is set to automatic.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| The certificate isn't issued | The DNS record must point at this server, and ports 80 and 443 must be open. See `docker compose logs caddy`. |
| A player says it *could not reach* the server | Use `https://` and no port number. Open the same address in a browser at that site. Check the site's firewall or web filter allows the domain. |
| A player pairs but then shows offline | The site's firewall may be blocking WebSockets. Ask IT to allow WebSocket traffic to the domain. |
| The dashboard signs you out straight away | You're using `http://`. Use the `https://` address. |
| An old Android or webOS screen fails with a certificate error | The device's clock is wrong, or its system certificates are too old for Let's Encrypt. Set the correct date and time and update the device firmware. |
| Uploads fail on large videos | Using nginx? Raise `client_max_body_size`. |
| Every visitor shows the same address in the audit log | `SIGNMASTER_TRUSTED_PROXIES` must include the proxy's address. |

Run the built-in check:

```bash
docker compose exec signmaster signmaster doctor
```
