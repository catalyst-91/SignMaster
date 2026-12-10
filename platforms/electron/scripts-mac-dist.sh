#!/usr/bin/env bash
# Build the macOS apps one architecture at a time. Building x64 and arm64 together makes both
# disk images use the same "/Volumes/Signmaster Player" mount, and macOS runners then fail with
# "hdiutil detach ... resource busy" (this stopped the 1.2.0 release). Each build is retried after
# force-unmounting anything left behind.
set -euo pipefail
cd "$(dirname "$0")"
extra=()
if [ -z "${CSC_LINK:-}" ]; then
  unset CSC_LINK CSC_KEY_PASSWORD
  export CSC_IDENTITY_AUTO_DISCOVERY=false
  extra=(-c.mac.identity=null)
fi
npm run bundle
for arch in arm64 x64; do
  ok=
  for try in 1 2 3; do
    if npx electron-builder --mac dmg zip "--$arch" "${extra[@]}"; then ok=1; break; fi
    echo "macOS $arch build failed (try $try); unmounting leftovers and retrying"
    for v in /Volumes/Signmaster*; do [ -d "$v" ] && hdiutil detach -force "$v" || true; done
    sleep 10
  done
  [ -n "$ok" ] || { echo "macOS $arch build failed 3 times"; exit 1; }
done
ls -la dist
