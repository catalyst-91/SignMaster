// Signmaster Player for Windows, Linux and macOS: a locked-down, full-screen Chromium window running the
// HTML5 player from a privileged app:// origin (so the service worker and offline cache work),
// with a native bridge for display power, screenshots, storage, discovery and audio routing.
"use strict";
const { app, BrowserWindow, globalShortcut, ipcMain, protocol, net, powerSaveBlocker, screen } = require("electron");
const path = require("path");
const os = require("os");
const { pathToFileURL } = require("url");
const native = require("./native");
const updater = require("./updater");
const { AirPlayReceiver, findUxplay } = require("./airplay");
const autostart = require("./autostart");

protocol.registerSchemesAsPrivileged([{ scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, allowServiceWorkers: true, stream: true } }]);
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
// WebRtcHideLocalIpsWithMdns off: for guest screen sharing the player offers its real LAN address
// rather than a random .local name, so a guest's browser can reach it even where multicast DNS doesn't work.
app.commandLine.appendSwitch("disable-features", "HardwareMediaKeyHandling,WebRtcHideLocalIpsWithMdns");
if (!app.requestSingleInstanceLock()) app.quit();

let win = null;
let cfg = {};
let peer = null; // site-local sharing server, while the site has sharing turned on
const peerWaits = new Map();
let peerSeq = 0;

/** Ask the player page for a slice of a cached file (the cache lives in the page's IndexedDB). */
function readFromPage(sha, start, end) {
  if (!win) return Promise.resolve(null);
  const id = ++peerSeq;
  return new Promise((resolve) => {
    const t = setTimeout(() => { peerWaits.delete(id); resolve(null); }, 20000);
    peerWaits.set(id, (r) => { clearTimeout(t); peerWaits.delete(id); resolve(r); });
    win.webContents.send("sm:peerRead", id, sha, start, end);
  });
}
const PEER_URL = /^http:\/\/(10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+|192\.168\.\d+\.\d+):\d{4,5}\/sm-peer\/v1\/blob\/[0-9a-f]{64}$/;
const kiosk = !process.argv.includes("--windowed");

function createWindow() {
  const d = screen.getPrimaryDisplay();
  // Span every display when asked (one player driving a video wall over several outputs).
  const span = process.argv.includes("--span") || cfg.span_displays;
  const bounds = span ? screen.getAllDisplays().reduce((b, x) => ({
    x: Math.min(b.x, x.bounds.x), y: Math.min(b.y, x.bounds.y),
    r: Math.max(b.r, x.bounds.x + x.bounds.width), btm: Math.max(b.btm, x.bounds.y + x.bounds.height),
  }), { x: Infinity, y: Infinity, r: -Infinity, btm: -Infinity }) : null;
  win = new BrowserWindow({
    ...(bounds ? { x: bounds.x, y: bounds.y, width: bounds.r - bounds.x, height: bounds.btm - bounds.y } : { ...d.bounds }),
    backgroundColor: "#000000", frame: !kiosk, kiosk: kiosk && !span, fullscreen: kiosk && !span, autoHideMenuBar: true, show: false,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, sandbox: true, backgroundThrottling: false },
  });
  win.once("ready-to-show", () => win.show());
  win.loadURL("app://player/index.html");
  win.webContents.on("render-process-gone", () => setTimeout(() => win && win.reload(), 2000));
  win.webContents.on("unresponsive", () => setTimeout(() => win && win.reload(), 10000));
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (e, url) => { if (!url.startsWith("app://")) e.preventDefault(); });
  if (kiosk) win.webContents.on("before-input-event", (e, input) => { if (input.alt && input.key === "F4") e.preventDefault(); });
}

app.whenReady().then(async () => {
  cfg = native.loadConfig(app.getPath("userData"));
  // A way out of kiosk mode for whoever is standing at the screen with a keyboard.
  globalShortcut.register("CommandOrControl+Shift+Q", () => app.quit());
  const root = path.join(__dirname, "app");
  protocol.handle("app", (req) => {
    const u = new URL(req.url);
    const rel = decodeURIComponent(u.pathname).replace(/^\/+/, "") || "index.html";
    const file = path.normalize(path.join(root, rel));
    if (!file.startsWith(root)) return new Response("forbidden", { status: 403 });
    // A missing file (a font that wasn't bundled, say) is a 404, not an error in the log.
    return net.fetch(pathToFileURL(file).toString()).catch(() => new Response("not found", { status: 404 }));
  });
  powerSaveBlocker.start("prevent-display-sleep");
  // Launch on startup: the screen's last choice, else the provisioning file, else on.
  const autoOpts = () => ({ app, home: os.homedir(), execPath: process.execPath });
  const autoSaved = autostart.loadState(app.getPath("userData"));
  let autoResult = app.isPackaged ? autostart.setAutostart(autoSaved ?? cfg.autostart !== false, autoOpts()) : { requested: false, applied: null, method: "development" };

  const audioNative = process.platform === "linux" && (await native.run("pactl", ["info"])).ok;
  const updaterKind = updater.updaterKind({ isPackaged: app.isPackaged });
  const airplay = new AirPlayReceiver({ bin: findUxplay(), log: (m) => console.log(m) });
  app.on("before-quit", () => airplay.stop());
  ipcMain.handle("sm:airplay", (_e, enabled, name) => airplay.set(!!enabled, String(name || "")));
  ipcMain.on("sm:boot", (e) => {
    e.returnValue = {
      platform: { win32: "windows", darwin: "macos" }[process.platform] || "linux", server: cfg.server, enrollment_key: cfg.enrollment_key,
      capabilities: { native_wrapper: "electron", electron: process.versions.electron, os: `${os.type()} ${os.release()}`,
        audio_output_control: audioNative ? "native" : "sink", display_power_control: true, screenshot: true, reboot: true, discovery: true, peer_sharing: cfg.peer_sharing !== false,
        shell_version: app.getVersion(), arch: process.arch, updater: updaterKind, airplay: !!airplay.bin },
    };
  });
  ipcMain.handle("sm:deviceInfo", async () => ({ uid: await native.machineId(), model: `${os.type()} ${os.arch()}`, os_version: `${os.type()} ${os.release()}`, serial: os.hostname() }));
  ipcMain.handle("sm:autostart", (_e, on) => {
    if (typeof on === "boolean" && app.isPackaged) {
      autostart.saveState(app.getPath("userData"), on);
      autoResult = autostart.setAutostart(on, autoOpts());
    }
    return autoResult;
  });
  ipcMain.handle("sm:setDisplayPower", (_e, on) => native.setDisplayPower(on));
  ipcMain.handle("sm:reboot", () => native.reboot());
  ipcMain.handle("sm:screenshot", async () => (win ? (await win.webContents.capturePage()).resize({ width: 960 }).toDataURL() : null));
  ipcMain.handle("sm:storage", () => native.storage(app.getPath("userData")));
  ipcMain.handle("sm:discover", (_e, ms) => native.discover(Math.min(Number(ms) || 3000, 10000)));
  ipcMain.handle("sm:displayResolution", () => { const d = screen.getPrimaryDisplay(); return { width: Math.round(d.size.width * d.scaleFactor), height: Math.round(d.size.height * d.scaleFactor) }; });
  ipcMain.handle("sm:setAudioOutput", (_e, o) => native.setAudioOutput(String(o)));
  ipcMain.handle("sm:updateApp", async (_e, url, sha256, version) => {
    try {
      return await updater.applyUpdate({ url: String(url || ""), sha256: String(sha256 || ""), version: String(version || ""),
        kind: updaterKind, quit: () => app.quit(), relaunch: (o) => app.relaunch(o) });
    } catch (e) { return { error: String(e && e.message || e) }; }
  });
  ipcMain.on("sm:peerReply", (_e, id, r) => { const w = peerWaits.get(id); if (w) w(r && r.data ? r : null); });
  ipcMain.handle("sm:peerShare", async (_e, enabled, key) => {
    if (cfg.peer_sharing === false) return null;
    try {
      if (!enabled || !key) { if (peer) { await peer.close(); peer = null; } return null; }
      if (peer) peer.setKey(String(key));
      else peer = await native.createPeerServer({ port: Number(cfg.peer_port) || 8788, key: String(key), read: readFromPage });
      return { port: peer.port, addresses: native.lanAddresses() };
    } catch (e) { return { error: String(e && e.message || e) }; }
  });
  ipcMain.handle("sm:peerFetch", async (_e, url, key, start, end) => {
    if (!PEER_URL.test(String(url))) return { status: 400, data: null };
    try { return await native.peerFetch(String(url), String(key), Number(start), Number(end)); }
    catch (e) { return { status: 0, data: null, error: String(e && e.message || e) }; }
  });
  ipcMain.handle("sm:audioOutputs", () => (process.platform === "linux" ? native.linuxAudioOutputs() : []));
  createWindow();
});

app.on("second-instance", () => { if (win) { win.show(); win.focus(); } });
app.on("window-all-closed", () => app.quit());

app.on("will-quit", () => globalShortcut.unregisterAll());
