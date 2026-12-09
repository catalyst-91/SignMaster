# Automatic updates

SIGNMASTER keeps the server and most players up to date by itself. Settings are in the dashboard
under **System → Updates**.

![System → Updates](screenshots/updates.png)

## How it works

1. Twice a day the server asks the release feed for the newest version: GitHub Releases for this
   repository by default, or another address set with `SIGNMASTER_UPDATE_URL`.
2. When a newer version exists, the Updates tab says so and links to what changed.
3. In the **update window** (02:00 to 05:00 in the server's time zone unless you change it), the
   server installs the update, and players that can update themselves are told to.
4. Before anything is installed, every file is checked against the release's published
   `SHA256SUMS.txt`. Files are downloaded only over HTTPS from GitHub (or your feed's own host). A
   release without checksums is never installed.

Choose **Only tell me** for server updates if you prefer to install them yourself, and
**Don't update players** to keep players on their current version. To stop all contact with the
release feed (for example, on an isolated network), set `SIGNMASTER_UPDATE_CHECK=false`.

## The server

| Installed with | What happens |
|---|---|
| Windows installer | The server backs up, downloads the new installer and runs it silently from a one-off scheduled task (so stopping the service does not stop the installer). Settings, data and the port are kept. |
| Ubuntu script (`install-ubuntu.sh`) | The server backs up and asks the root `signmaster-update` service to install. It builds the new version beside the running one in `/opt/signmaster/venvs/<version>`, switches over, migrates the database and waits for `/healthz` to report the new version. If the new version doesn't start, it switches back to the previous version and restores the database snapshot it took just before. The result is in `/var/lib/signmaster/updates/last-result.json`. |
| macOS script (`install-macos.sh`) | Not automatic yet. The Updates tab says an update exists; download the new `signmaster-server-macos.tar.gz` and run the script again. |
| Docker | The Updates tab shows the command: `docker compose pull && docker compose up -d`. A container cannot replace its own image; tools such as Watchtower can do it on a schedule. |
| Source checkout | The Updates tab says an update exists; `git pull` and rebuild. |

Each version is tried automatically once. If an install fails, the tab shows why and the server
keeps running the previous version; **Install now** tries again. Every install starts with a backup
(kind `pre-update` on the Backup and restore tab).

### Pop-up after signing in

- **An update is waiting:** admins see a pop-up the first time they sign in (once per browser
  session) with the new version, its notes, when it will install by itself, and **Install now**
  where the server can install updates. If the last install failed, it says why.
- **After an update:** everyone sees **What's new** once, the next time they open the dashboard,
  with the changes since their last visit (several releases if they've been away). **Got it**
  hides it until the next update. New accounts don't get it for the version they started on.

The notes come from `server/signmaster/CHANGELOG.md`, a copy of `docs/CHANGELOG.md` shipped inside
the server, so they work offline. A test fails if the two differ.

On Ubuntu you can also check or install from a shell:

```bash
sudo -u signmaster SIGNMASTER_DATA_DIR=/var/lib/signmaster /opt/signmaster/venv/bin/python -m signmaster self-update
```

```bash
sudo systemctl start signmaster-update
```

Ubuntu installs made before automatic updates existed: run `install-ubuntu.sh` from a new release
once. It sets up the versioned folders and the updater service.

## Players

The server keeps a copy of each player update in `<data folder>/updates/<version>/`, so players
download it from the server and need no internet access. The player checks the file's SHA-256
(sent with the update command) before installing.

| Player | Updates |
|---|---|
| Windows (installer) | Automatically: runs the new installer silently and restarts. The installer is per-user, so no administrator prompt appears. |
| Linux AppImage | Automatically: replaces the AppImage file and restarts. |
| Linux `.deb` | Update with `sudo apt install ./signmaster-player-linux-<arch>.deb` from the new release. |
| Android, APK from the Releases page | Automatically. Silent when the player is the device owner; otherwise Android asks once on screen to allow installs from the app and to confirm the update. Android also checks that the new APK is signed with the same key. |
| Android, from Google Play | Google Play updates it. |
| Browser player | Loads from the server, so it reloads itself once after a server update. |
| Samsung Tizen, LG webOS, BrightSign | Reinstall the new package (see each install guide). The Updates tab counts players that need this. |

**Update players now** on the Updates tab sends the update straight away, outside the window. A
player that fails to update is not asked again for six hours.

## Publishing a release

Give the **Unreleased** section of `docs/CHANGELOG.md` its version heading (for example
`## 1.2.0 (9 January 2027)`), copy the file to `server/signmaster/CHANGELOG.md`, then push a tag
such as `v1.2.0`. The release workflow stamps that version into every package
(`tools/set_version.mjs`), builds the server installers, the players and the Docker image, and
publishes them with `SHA256SUMS.txt`. Servers pick the release up within 12 hours.

## Security notes

- Integrity rests on `SHA256SUMS.txt`, downloaded over HTTPS from the same release. Anyone who can
  publish releases on the repository can ship an update, so protect it (two-factor
  authentication, protected tags).
- The Ubuntu updater runs as root but takes nothing from the unprivileged service except "please
  check now". It reads the release feed address from its own environment
  (`/etc/signmaster/signmaster.env`), never from the database.
- Players on plain HTTP receive the checksum and the file over the same connection. Use HTTPS
  between players and server where the network is not trusted.
