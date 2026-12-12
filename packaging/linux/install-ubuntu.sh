#!/usr/bin/env bash
# Native install on Ubuntu 22.04/24.04 (run from the extracted release or repository root, as root).
# A release archive already contains the built dashboard and player, so Node.js is only needed
# when installing from a plain source checkout (Node 18 or later; Ubuntu 22.04's own is too old).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run as root (sudo)."; exit 1; }
apt-get update
apt-get install -y python3 python3-venv ffmpeg poppler-utils
# LibreOffice turns PowerPoint slides into images; the fonts match Calibri and Cambria widths.
apt-get install -y --no-install-recommends libreoffice-impress fonts-liberation2 fonts-crosextra-carlito fonts-crosextra-caladea
prebuilt=0
[ -f server/signmaster/static/web/index.html ] && [ -f server/signmaster/static/player/index.html ] && prebuilt=1
if [ "$prebuilt" = 0 ]; then
  command -v node >/dev/null || apt-get install -y nodejs npm
  major=$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)
  if [ "$major" -lt 18 ]; then
    echo "Node.js 18 or later is needed to build from source (found ${major}). Install Node 20 LTS"
    echo "(https://nodejs.org) or use a release archive, which includes the built files."
    exit 1
  fi
fi
id signmaster >/dev/null 2>&1 || useradd --system --home /var/lib/signmaster --shell /usr/sbin/nologin signmaster
install -d -o signmaster -g signmaster /var/lib/signmaster
install -d /etc/signmaster /opt/signmaster
if [ "$prebuilt" = 0 ]; then
  (cd player && npm ci --no-audit --no-fund && node build.mjs)
  (cd web && npm ci --no-audit --no-fund && npm run build)
fi
# Each version gets its own virtualenv; /opt/signmaster/venv points at the running one, so the
# automatic updater can switch versions and switch back if a new one fails.
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' server/signmaster/__init__.py)
venv="/opt/signmaster/venvs/${version}"
rm -rf "$venv"
python3 -m venv "$venv"
"$venv/bin/pip" install --upgrade pip
"$venv/bin/pip" install -r server/requirements.txt
"$venv/bin/pip" install ./server
if [ -d /opt/signmaster/venv ] && [ ! -L /opt/signmaster/venv ]; then rm -rf /opt/signmaster/venv; fi
ln -sfn "$venv" /opt/signmaster/venv
echo linux-service > /opt/signmaster/install-kind
sudo -u signmaster env SIGNMASTER_DATA_DIR=/var/lib/signmaster /opt/signmaster/venv/bin/python -m signmaster migrate
[ -f /etc/signmaster/signmaster.env ] || echo "SIGNMASTER_TIMEZONE=Australia/Brisbane" > /etc/signmaster/signmaster.env
install -m 644 packaging/linux/signmaster.service /etc/systemd/system/signmaster.service
install -m 644 packaging/linux/signmaster-update.service /etc/systemd/system/signmaster-update.service
install -m 644 packaging/linux/signmaster-update.path /etc/systemd/system/signmaster-update.path
install -d -o signmaster -g signmaster /var/lib/signmaster/updates
systemctl daemon-reload
systemctl enable --now signmaster
systemctl enable --now signmaster-update.path
command -v ufw >/dev/null && ufw status | grep -q active && { ufw allow 8080/tcp; ufw allow 8089/udp; } || true
echo "SIGNMASTER is running. Open http://$(hostname -I | awk '{print $1}'):8080 to create the administrator."
