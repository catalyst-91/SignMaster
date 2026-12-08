# Browser player

Any screen with a modern web browser can be a player, with nothing to install: a smart TV or
signage display with a browser or URL launcher, a Chromebox, a kiosk PC, or a tablet.

## Start it

Open this address on the screen:

```
http://<server>:8080/player
```

The page shows a pairing code. In the dashboard, go to **Players → Pair a player** and enter the
code. The browser remembers the pairing, so it carries on after a restart.

Supported: current Chrome, Edge, Firefox and Safari, and Chromium-based signage browsers. Tested
with Chromium.

## Full screen and kiosk mode

Browsers only go full screen after a tap or key press. For unattended screens, start the browser
in kiosk mode:

```bash
chromium --kiosk --autoplay-policy=no-user-gesture-required http://192.168.1.20:8080/player
```

On Windows, the same flags work with `msedge.exe` or `chrome.exe`. The autoplay flag lets videos
with sound start without a tap.

## Offline playback

The player saves media in the browser's storage (IndexedDB) and keeps playing when the server
can't be reached. The page itself is cached for offline use only over HTTPS or on `localhost`;
over plain HTTP, the browser must be able to reach the server to load the player after a reboot.
Serve Signmaster over HTTPS for screens that must start without the network.

## Options in the address

| Address | Effect |
|---|---|
| `/player?server=https://signs.example.com` | Connect to a different server than the page came from |

## Limits compared with the installed players

A browser can't turn the screen off, reboot, take screenshots or choose the audio output. The
dashboard shows these commands as unsupported for browser players. Screen off is shown as black.
Use one of the installed players when you need them.
