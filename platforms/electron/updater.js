// Self-update for the packaged player. The server sends update_app with a URL on the server and
// the file's SHA-256 (from the release's SHA256SUMS.txt); nothing is installed unless it matches.
//   Windows (NSIS installer, per-user): run the new installer silently; it closes this app,
//     installs over it and starts it again (--force-run).
//   Linux AppImage: replace the AppImage file in place and relaunch.
//   Linux .deb or an unpackaged app: not self-updating (update with apt or a new download).
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawn } = require("child_process");
const { Readable } = require("stream");
const { pipeline } = require("stream/promises");

/** How this copy of the player can update itself: "nsis", "appimage" or null. */
function updaterKind({ platform = process.platform, isPackaged = false, env = process.env } = {}) {
  if (!isPackaged) return null;
  if (platform === "win32") return "nsis";
  if (platform === "linux" && env.APPIMAGE) return "appimage";
  return null;
}

async function sha256File(file) {
  const h = crypto.createHash("sha256");
  await pipeline(fs.createReadStream(file), h);
  return h.digest("hex");
}

/** Download url to dest, refusing anything whose SHA-256 differs from expected. */
async function downloadVerified(url, expected, dest, { fetchImpl = globalThis.fetch } = {}) {
  if (!/^[0-9a-f]{64}$/i.test(String(expected || ""))) throw new Error("no valid checksum supplied");
  if (!/^https?:\/\//.test(String(url || ""))) throw new Error("bad update URL");
  const res = await fetchImpl(url);
  if (!res.ok || !res.body) throw new Error(`download failed: HTTP ${res.status}`);
  const part = dest + ".part";
  const h = crypto.createHash("sha256");
  const body = typeof res.body.getReader === "function" ? Readable.fromWeb(res.body) : res.body;
  const out = fs.createWriteStream(part);
  body.on("data", (c) => h.update(c));
  await pipeline(body, out);
  const got = h.digest("hex");
  if (got !== expected.toLowerCase()) {
    fs.rmSync(part, { force: true });
    throw new Error("checksum mismatch; update discarded");
  }
  fs.renameSync(part, dest);
  return dest;
}

/** Download, verify and start installing. `quit` and `relaunch` come from Electron's app. */
async function applyUpdate({ url, sha256, version, kind, env = process.env, tmpdir = os.tmpdir(),
  fetchImpl, spawnImpl = spawn, quit, relaunch, delayMs = 3000 }) {
  if (!kind) return { error: "this install cannot update itself (installed from a .deb or not packaged)" };
  const safeVersion = String(version || "update").replace(/[^0-9A-Za-z._-]/g, "_");
  if (kind === "nsis") {
    const file = path.join(tmpdir, `SignmasterPlayer-Setup-${safeVersion}.exe`);
    await downloadVerified(url, sha256, file, { fetchImpl });
    // Detached so it outlives this process; the installer closes the app and restarts it after.
    setTimeout(() => {
      spawnImpl(file, ["/S", "--force-run"], { detached: true, stdio: "ignore" }).unref();
      setTimeout(quit, 1500);
    }, delayMs);
    return { installing: version, method: "nsis" };
  }
  if (kind === "appimage") {
    const target = env.APPIMAGE;
    const incoming = target + ".new";
    await downloadVerified(url, sha256, incoming, { fetchImpl });
    fs.chmodSync(incoming, 0o755);
    fs.renameSync(incoming, target); // atomic on the same filesystem; the running copy stays mapped
    setTimeout(() => { relaunch({ execPath: target }); quit(); }, delayMs);
    return { installing: version, method: "appimage" };
  }
  return { error: `unknown updater ${kind}` };
}

module.exports = { updaterKind, sha256File, downloadVerified, applyUpdate };
