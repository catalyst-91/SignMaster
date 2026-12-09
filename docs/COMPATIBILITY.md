# Compatibility

What each platform supports, and how far each has been tested. **Tested** means automated tests
in this repository ran and passed. **Built** means the package was produced. **Not tested** means
neither has happened yet. No physical signage hardware has been tested.

## Server

| Platform | Status |
|---|---|
| Linux, Python 3.13 (source install) | Tested: 98 server tests, end-to-end test. CI runs Python 3.12 |
| Docker image | Dockerfile written; full image build not completed here (network policy blocked Debian package downloads). Built in CI on each push |
| Ubuntu 22.04/24.04 install script | Reviewed; not run end to end on a clean machine |
| Windows 10/11, Server 2019+ installer | CI workflow builds, installs, health-checks and uninstalls it; not yet run |
| Python 3.11 | Expected to work; not tested |

## Players

| Feature | Browser | Windows (Electron) | macOS (Electron) | Linux / Pi (Electron) | Android | Samsung Tizen | LG webOS | BrightSign |
|---|---|---| --- |---|---|---|---|---|
| Playback, layouts, widgets | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Offline playback | Yes¹ | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Find server on network | No | Yes | Yes | Yes | Yes | No | No | No |
| Screen off/on | Black screen | Monitor standby | Display sleep and wake | CEC, wlr-randr, xset, vcgencmd | Device admin (off), wake lock (on) | Panel mute | SCAP | Video output |
| Remote reboot | No | Yes | Yes³ | Yes² | Device owner only | Yes | Yes | Yes |
| Screenshot | No | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Choose HDMI or audio jack | No | Default device | Default device | Yes (PulseAudio/PipeWire) | No (mute only) | No (mute only) | No (mute only) | Yes |
| Volume | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Yes |
| Multi-output wall from one player | No | Yes (`--span`) | Yes (`--span`) | Yes (`--span`) | No | No | No | No |
| Touch actions | Yes | Yes | Yes | Yes | Yes | Yes | Yes | Not wired up yet |
| **Test status** | Tested in Chromium (e2e, 9 checks) | Native helpers unit-tested; app not run | Apple silicon build made, signature checked and started on GitHub's macOS machines on every change; Intel build made only by the release workflow, not started; native helpers and updater unit-tested; not run on a real Mac yet | Native helpers unit-tested; app not run | Not built here (no Android SDK); built in CI | Packaged player run in Chromium from `file://` | Packaged player paired and played in Chromium from `file://` | Package built; not run |

¹ The player page itself is cached for offline start only over HTTPS or on `localhost`.
² Needs permission to run `systemctl reboot`; see the [Linux guide](install/linux-player.md).
³ macOS asks once to let the player control System Events; see the [macOS guide](install/macos-player.md).

## Media formats

The player uses each platform's own decoders.

| Format | Support |
|---|---|
| JPEG, PNG, WebP, GIF, SVG | All platforms |
| H.264 MP4 up to 1080p | All platforms |
| H.264 4K, H.265/HEVC | Depends on hardware; test on your devices |
| WebM (VP9) | Browser, Electron, Android |
| PDF (uploaded) | Pages converted to images on the server |
| PowerPoint, Word, Excel | Shown through Microsoft 365 online embeds (Office element), not uploaded |
| HTML packages (.zip) | Uploaded and played as a web page |
| MP3, AAC, WAV audio | All platforms |

## Dashboard browsers

Current Chrome, Edge, Firefox and Safari. Screenshots in the README were taken in Chromium.
