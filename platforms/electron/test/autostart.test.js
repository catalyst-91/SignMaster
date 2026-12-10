"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const autostart = require("../autostart");

test("linux: writes and removes an XDG autostart entry", () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sm-auto-"));
  const env = {};
  const on = autostart.setAutostart(true, { platform: "linux", home, execPath: "/opt/SIGNMASTER Player/signmaster", env });
  const file = path.join(home, ".config", "autostart", autostart.DESKTOP_NAME);
  assert.deepStrictEqual(on, { requested: true, applied: true, method: "xdg-autostart" });
  const body = fs.readFileSync(file, "utf8");
  assert.match(body, /^\[Desktop Entry\]/);
  assert.match(body, /Exec="\/opt\/SIGNMASTER Player\/signmaster"/);  // spaces quoted
  const off = autostart.setAutostart(false, { platform: "linux", home, execPath: "x", env });
  assert.strictEqual(off.applied, false);
  assert.ok(!fs.existsSync(file));
});

test("linux: an AppImage starts through the AppImage and XDG_CONFIG_HOME is honoured", () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "sm-auto-"));
  const cfg = path.join(home, "cfg");
  autostart.setAutostart(true, { platform: "linux", home, execPath: "/tmp/.mount_x/signmaster", env: { APPIMAGE: "/home/kiosk/Signmaster.AppImage", XDG_CONFIG_HOME: cfg } });
  assert.match(fs.readFileSync(path.join(cfg, "autostart", autostart.DESKTOP_NAME), "utf8"), /Exec=\/home\/kiosk\/Signmaster.AppImage/);
});

test("windows and macos: uses the login item and reports what the OS says", () => {
  let state = false;
  const app = { setLoginItemSettings: (o) => { state = o.openAtLogin; }, getLoginItemSettings: () => ({ openAtLogin: state }) };
  assert.deepStrictEqual(autostart.setAutostart(true, { platform: "win32", app }), { requested: true, applied: true, method: "login-item" });
  assert.strictEqual(autostart.setAutostart(false, { platform: "darwin", app }).applied, false);
  const broken = { setLoginItemSettings: () => { throw new Error("denied"); }, getLoginItemSettings: () => ({}) };
  const r = autostart.setAutostart(true, { platform: "win32", app: broken });
  assert.strictEqual(r.applied, null);
  assert.match(r.error, /denied/);
});

test("the last choice is remembered, first run has none", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "sm-auto-"));
  assert.strictEqual(autostart.loadState(dir), null);
  autostart.saveState(dir, false);
  assert.strictEqual(autostart.loadState(dir), false);
});
