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
| Docker image (`ghcr.io/catalyst-91/signmaster`) | CI and release workflows | **Yes**, in CI on 8 December 2026: built, started, `/healthz` answered |
| Windows server installer (`SIGNMASTER-Server-Setup.exe`) | `windows.yml` (Inno Setup, PyInstaller, WinSW) | **Yes**, on a GitHub Windows runner on 8 December 2026: silent install, service running, `/healthz` answered, silent uninstall |
| Windows player (`SignmasterPlayer-Setup.exe`) | `players.yml` (electron-builder) | **Yes**, on a GitHub Windows runner on 8 December 2026; not run on a screen |
| Linux player AppImage and .deb, x64 and arm64 | `players.yml` (electron-builder) | **Yes**, in CI on 8 December 2026 (`signmaster-player-linux-x86_64.AppImage`, `-arm64.AppImage`, `-amd64.deb`, `-arm64.deb`); not run on a screen |
| Android APK and Play bundle (`signmaster-player.apk`, `.aab`) | `players.yml` (Gradle); signed when the signing secrets are set, otherwise a debug APK | **Debug APK yes**, in CI on 8 December 2026 (the signing secrets aren't set yet, so no signed APK or bundle). Upload key generated and checked with `jarsigner`. Not installed on a device |

Earlier problems fixed while getting these builds through: the server's dependencies could not be
installed together (python-dateutil versions), the Docker image lacked the font build script,
the `.deb` package needed a homepage and maintainer, the Android project needed AndroidX enabled,
and the `setup-android` action no longer works on GitHub's runners.

## Signing

- **Android:** release signing is set up. Add the signing secrets
  ([android-signing.md](store/android-signing.md)) and CI signs the APK and the Play bundle.
- **Windows:** the installers aren't code-signed yet, so Windows shows a SmartScreen warning.
- **Samsung Tizen:** the widget must be signed with your Samsung certificate
  ([samsung-certificate.md](store/samsung-certificate.md)).

See [THIRD_PARTY.md](THIRD_PARTY.md) for costs.

## Making a release

```bash
git tag v0.1.0 && git push origin v0.1.0
```

The workflow builds every artifact above, writes `SHA256SUMS.txt`, pushes the Docker image and
publishes a GitHub release. The README's download links point at the newest release, so they
work once the first release exists.
