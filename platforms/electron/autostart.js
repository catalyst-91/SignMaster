// Launch on system startup. Windows and macOS: the OS login item (Electron's setLoginItemSettings).
// Linux: an XDG autostart entry (~/.config/autostart/signmaster-player.desktop), which GNOME, KDE,
// XFCE, LXDE and most kiosk sessions honour. The last choice is kept in the user data folder, so a
// screen someone turned off stays off after an update; first run follows the provisioning file
// ("autostart": false to opt out), and is on by default.
"use strict";
const fs = require("fs");
const path = require("path");

const DESKTOP_NAME = "signmaster-player.desktop";

/** The .desktop file. An AppImage must be started through the AppImage, not the extracted binary. */
function desktopEntry(execPath) {
  const q = /[\s"'\\]/.test(execPath) ? `"${execPath.replace(/(["\\$`])/g, "\\$1")}"` : execPath;
  return [
    "[Desktop Entry]",
    "Type=Application",
    "Name=SIGNMASTER Player",
    "Comment=Digital signage player",
    `Exec=${q}`,
    "X-GNOME-Autostart-enabled=true",
    "X-GNOME-Autostart-Delay=5",
    "Terminal=false",
    "",
  ].join("\n");
}

function linuxPath(home, env = process.env) {
  const base = env.XDG_CONFIG_HOME || path.join(home, ".config");
  return path.join(base, "autostart", DESKTOP_NAME);
}

/** Turn launch-on-startup on or off. Returns what the OS reports afterwards. */
function setAutostart(on, { platform = process.platform, app, home, execPath, env = process.env, fsm = fs } = {}) {
  if (platform === "linux") {
    const file = linuxPath(home, env);
    try {
      if (on) {
        fsm.mkdirSync(path.dirname(file), { recursive: true });
        fsm.writeFileSync(file, desktopEntry(env.APPIMAGE || execPath));
      } else if (fsm.existsSync(file)) fsm.unlinkSync(file);
      return { requested: on, applied: fsm.existsSync(file), method: "xdg-autostart" };
    } catch (e) {
      return { requested: on, applied: null, method: "xdg-autostart", error: String(e.message || e) };
    }
  }
  try {
    app.setLoginItemSettings({ openAtLogin: !!on });
    return { requested: on, applied: !!app.getLoginItemSettings().openAtLogin, method: "login-item" };
  } catch (e) {
    return { requested: on, applied: null, method: "login-item", error: String(e.message || e) };
  }
}

function stateFile(userData) { return path.join(userData, "autostart.json"); }

/** The saved choice, or null on first run. */
function loadState(userData, fsm = fs) {
  try { const v = JSON.parse(fsm.readFileSync(stateFile(userData), "utf8")); return typeof v.on === "boolean" ? v.on : null; } catch { return null; }
}

function saveState(userData, on, fsm = fs) {
  try { fsm.writeFileSync(stateFile(userData), JSON.stringify({ on: !!on })); } catch { /* read-only profile */ }
}

module.exports = { desktopEntry, linuxPath, setAutostart, loadState, saveState, DESKTOP_NAME };
