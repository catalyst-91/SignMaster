#!/usr/bin/env bash
# Native install on Ubuntu 22.04/24.04 from a source checkout (run from the repository root as root).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Run as root (sudo)."; exit 1; }
apt-get update
apt-get install -y python3 python3-venv ffmpeg poppler-utils nodejs npm
id signmaster >/dev/null 2>&1 || useradd --system --home /var/lib/signmaster --shell /usr/sbin/nologin signmaster
install -d -o signmaster -g signmaster /var/lib/signmaster
install -d /etc/signmaster /opt/signmaster
(cd player && npm ci --no-audit --no-fund && node build.mjs)
(cd web && npm ci --no-audit --no-fund && npm run build)
python3 -m venv /opt/signmaster/venv
/opt/signmaster/venv/bin/pip install --upgrade pip
/opt/signmaster/venv/bin/pip install -r server/requirements.txt
/opt/signmaster/venv/bin/pip install ./server
[ -f /etc/signmaster/signmaster.env ] || echo "SIGNMASTER_TIMEZONE=Australia/Brisbane" > /etc/signmaster/signmaster.env
install -m 644 packaging/linux/signmaster.service /etc/systemd/system/signmaster.service
systemctl daemon-reload
systemctl enable --now signmaster
command -v ufw >/dev/null && ufw status | grep -q active && { ufw allow 8080/tcp; ufw allow 8089/udp; } || true
echo "SIGNMASTER is running. Open http://$(hostname -I | awk '{print $1}'):8080 to create the administrator."
