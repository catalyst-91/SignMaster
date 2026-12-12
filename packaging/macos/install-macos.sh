#!/usr/bin/env bash
# Install or update the Signmaster server on macOS 12 or later (Apple silicon or Intel).
# Run from the extracted release folder as an admin user (not with sudo): it uses Homebrew for
# Python, ffmpeg and poppler, and asks for your password for the system parts.
#   ./packaging/macos/install-macos.sh            install or update
#   ./packaging/macos/install-macos.sh --uninstall remove the service (keeps your data)
set -euo pipefail
LABEL=io.signmaster.server
ROOT=/usr/local/signmaster          # versioned virtualenvs; venv -> the running one
DATA=/usr/local/var/signmaster      # database, media, backups
PLIST=/Library/LaunchDaemons/$LABEL.plist
SVC_USER=_signmaster
PORT=${SIGNMASTER_PORT:-8080}

[ "$(uname -s)" = Darwin ] || { echo "This script is for macOS."; exit 1; }
[ "$(id -u)" != 0 ] || { echo "Run this as your normal admin user, without sudo (Homebrew won't run as root)."; exit 1; }

if [ "${1:-}" = "--uninstall" ]; then
  sudo launchctl bootout system "$PLIST" 2>/dev/null || true
  sudo rm -f "$PLIST"
  echo "The Signmaster service is removed. Your data is still in $DATA and the program in $ROOT."
  exit 0
fi

[ -f server/signmaster/__init__.py ] || { echo "Run this from the extracted Signmaster folder."; exit 1; }
if [ ! -f server/signmaster/static/web/index.html ] || [ ! -f server/signmaster/static/player/index.html ]; then
  echo "This folder has no built dashboard. Use the release archive (signmaster-server-macos.tar.gz),"
  echo "or build it first: (cd player && npm ci && npm run build) && (cd web && npm ci && npm run build)"
  exit 1
fi

if ! command -v brew >/dev/null; then
  for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && eval "$("$b" shellenv)"; done
fi
command -v brew >/dev/null || { echo "Install Homebrew first (https://brew.sh), then run this again."; exit 1; }
brew install python@3.12 ffmpeg poppler
# LibreOffice turns PowerPoint slides into images. Set SIGNMASTER_SKIP_LIBREOFFICE=1 if you only upload PDFs.
[ "${SIGNMASTER_SKIP_LIBREOFFICE:-}" = 1 ] || brew list --cask libreoffice >/dev/null 2>&1 || brew install --cask libreoffice || echo "LibreOffice wasn't installed, so PowerPoint uploads won't convert. PDFs still work."
BREW=$(brew --prefix)
PY="$BREW/opt/python@3.12/bin/python3.12"
[ -x "$PY" ] || { echo "Python 3.12 from Homebrew wasn't found at $PY."; exit 1; }

echo "Your password is needed to install the service."
sudo -v

# A hidden service account, like the system's own _www or _mysql accounts.
if ! dscl . -read "/Users/$SVC_USER" >/dev/null 2>&1; then
  used=$(dscl . -list /Users UniqueID | awk '{print $2}'; dscl . -list /Groups PrimaryGroupID | awk '{print $2}')
  id_=""; for i in $(seq 450 499); do echo "$used" | grep -qx "$i" || { id_=$i; break; }; done
  [ -n "$id_" ] || { echo "No free service account number between 450 and 499."; exit 1; }
  sudo dscl . -create "/Groups/$SVC_USER" PrimaryGroupID "$id_"
  sudo dscl . -create "/Groups/$SVC_USER" RealName "Signmaster"
  sudo dscl . -create "/Users/$SVC_USER" UniqueID "$id_"
  sudo dscl . -create "/Users/$SVC_USER" PrimaryGroupID "$id_"
  sudo dscl . -create "/Users/$SVC_USER" UserShell /usr/bin/false
  sudo dscl . -create "/Users/$SVC_USER" NFSHomeDirectory "$DATA"
  sudo dscl . -create "/Users/$SVC_USER" RealName "Signmaster"
  sudo dscl . -create "/Users/$SVC_USER" IsHidden 1
fi

version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' server/signmaster/__init__.py)
venv="$ROOT/venvs/$version"
sudo mkdir -p "$ROOT/venvs" "$DATA"
sudo chown "$SVC_USER:$SVC_USER" "$DATA"
sudo chmod 750 "$DATA"
sudo rm -rf "$venv"
sudo "$PY" -m venv "$venv"
sudo "$venv/bin/pip" install --quiet --upgrade pip
sudo "$venv/bin/pip" install --quiet -r server/requirements.txt
sudo "$venv/bin/pip" install --quiet ./server
sudo ln -sfn "$venv" "$ROOT/venv"
echo macos-service | sudo tee "$ROOT/install-kind" >/dev/null

(cd / && sudo -u "$SVC_USER" env SIGNMASTER_DATA_DIR="$DATA" PATH="$BREW/bin:/usr/bin:/bin" "$ROOT/venv/bin/python" -m signmaster migrate)

sed -e "s#@ROOT@#$ROOT#g" -e "s#@DATA@#$DATA#g" -e "s#@BREW@#$BREW#g" -e "s#@USER@#$SVC_USER#g" -e "s#@PORT@#$PORT#g" \
  packaging/macos/io.signmaster.server.plist | sudo tee "$PLIST" >/dev/null
sudo chown root:wheel "$PLIST"
sudo chmod 644 "$PLIST"
sudo launchctl bootout system "$PLIST" 2>/dev/null || true
sudo launchctl bootstrap system "$PLIST"
sudo launchctl enable "system/$LABEL"

for i in $(seq 1 30); do curl -fs "http://localhost:$PORT/healthz" >/dev/null && break; sleep 2; done
if curl -fs "http://localhost:$PORT/healthz" >/dev/null; then
  ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo localhost)
  echo "Signmaster $version is running. Open http://$ip:$PORT to create the administrator."
  echo "macOS may ask whether Python can accept incoming connections: choose Allow so screens can reach it."
else
  echo "The service didn't answer. Its log is in $DATA/server.log"; exit 1
fi
