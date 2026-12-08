# Build status

What has been built, where, and what hasn't been built yet. Release files are produced by
[release.yml](../.github/workflows/release.yml) when a tag such as `v0.1.0` is pushed.

| Artifact | Built by | Built and checked so far |
|---|---|---|
| Server Python package (wheel) | `pip wheel server` | **Yes**, locally; contents checked |
| Dashboard (`static/web`) | `npm run build` in `web` | **Yes**, locally |
| Player (`static/player`) | `npm run build` in `player` | **Yes**, locally |
| webOS app folder (`signmaster-webos-app.zip`) | `platforms/package.mjs webos` | **Yes**, locally; run from `file://` in Chromium |
| Tizen widget (`signmaster-player.wgt`, unsigned) | `platforms/package.mjs tizen` | **Yes**, locally; not installed on a display |
| BrightSign SD card (`signmaster-brightsign.zip`) | `platforms/package.mjs brightsign` | **Yes**, locally; not run on a player |
| Ubuntu server archive (`signmaster-server-linux.tar.gz`) | release workflow | No, CI only |
| Docker image (`ghcr.io/catalyst-91/signmaster`) | CI and release workflows | No: the local build stopped at Debian package downloads (blocked network) |
| Windows server installer (`SIGNMASTER-Server-Setup.exe`) | `windows.yml` (Inno Setup, PyInstaller, WinSW) | No, needs a Windows runner |
| Windows player (`SignmasterPlayer-Setup.exe`) | `players.yml` (electron-builder) | No, CI only |
| Linux player AppImage and .deb, x64 and arm64 | `players.yml` (electron-builder) | No, CI only |
| Android APK (`signmaster-player.apk`, debug build) | `players.yml` (Gradle) | No, needs the Android SDK |

## Signing

None of the installers are code-signed. Windows shows a SmartScreen warning, the Android APK is a
debug build, and the Tizen widget must be signed by the user with a Samsung certificate. See
[THIRD_PARTY.md](THIRD_PARTY.md) for what signing needs.

## Making a release

```bash
git tag v0.1.0 && git push origin v0.1.0
```

The workflow builds every artifact above, writes `SHA256SUMS.txt`, pushes the Docker image and
publishes a GitHub release. The README's download links point at the newest release, so they
work once the first release exists.
