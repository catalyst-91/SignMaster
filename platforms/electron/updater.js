// Self-update for the packaged player. The server sends update_app with a URL on the server and
// the file's SHA-256 (from the release's SHA256SUMS.txt); nothing is installed unless it matches.
//   Windows (NSIS installer, per-user): run the new installer silently; it closes this app,
//     installs over it and starts it again (--force-run).
//   Linux AppImage: replace the AppImage file in place and relaunch.
//   macOS (.app): unpack the new .zip next to the old app with ditto, then a small detached script
//     waits for this app to quit, swaps the bundles and opens the new one. Needs the app in a folder
//     this user can write to (such as /Applications for an admin user), not running from the .dmg.
//   Linux .deb or an unpackaged app: not self-updating (update with apt or a new download).
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawn, spawnSync } = require("child_process");
const { Readable } = require("stream");
const { pipeline } = require("stream/promises");

/** The .app bundle that contains this executable, or null. */
function macAppPath(execPath) {
  const m = String(execPath || "").match(/^(.*?\.app)[\\/]Contents[\\/]MacOS[\\/][^\\/]+$/);
  return m ? m[1] : null;
}

/** How this copy of the player can update itself: "nsis", "appimage", "macapp" or null. */
function updaterKind({ platform = process.platform, isPackaged = false, env = process.env, execPath = process.execPath } = {}) {
  if (!isPackaged) return null;
  if (platform === "win32") return "nsis";
  if (platform === "linux" && env.APPIMAGE) return "appimage";
  if (platform === "darwin" && macAppPath(execPath)) return "macapp";
  return null;
}

// Waits for the old app to quit, swaps in the new bundle (keeping the old one if the move fails),
// clears the download flag so Gatekeeper doesn't ask again, and opens it.
const MAC_SWAP = `#!/bin/sh
pid="$1"; old="$2"; new="$3"
i=0; while kill -0 "$pid" 2>/dev/null && [ $i -lt 60 ]; do sleep 1; i=$((i+1)); done
mv "$old" "$old.previous" && mv "$new" "$old" && rm -rf "$old.previous" || { [ -d "$old.previous" ] && [ ! -d "$old" ] && mv "$old.previous" "$old"; }
xattr -cr "$old" 2>/dev/null
open "$old"
`;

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
  fetchImpl, spawnImpl = spawn, runImpl = spawnSync, execPath = process.execPath, pid = process.pid, quit, relaunch, delayMs = 3000 }) {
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
  if (kind === "macapp") {
    const appPath = macAppPath(execPath);
    if (!appPath) return { error: "can't find the app bundle" };
    if (appPath.startsWith("/Volumes/")) return { error: "the player is running from the disk image; drag it to Applications first" };
    const dir = path.dirname(appPath);
    try { fs.accessSync(dir, fs.constants.W_OK); } catch { return { error: `can't write to ${dir}; move the player to Applications (as an admin user)` }; }
    const zip = path.join(tmpdir, `SignmasterPlayer-mac-${safeVersion}.zip`);
    await downloadVerified(url, sha256, zip, { fetchImpl });
    // Unpack beside the old app so the final move is on the same disk.
    const stage = fs.mkdtempSync(path.join(dir, ".signmaster-update-"));
    const r = runImpl("/usr/bin/ditto", ["-x", "-k", zip, stage]);
    if (r.status !== 0) { fs.rmSync(stage, { recursive: true, force: true }); return { error: "couldn't unpack the update" }; }
    const found = fs.readdirSync(stage).find((n) => n.endsWith(".app"));
    if (!found) { fs.rmSync(stage, { recursive: true, force: true }); return { error: "the update has no app in it" }; }
    const script = path.join(tmpdir, `signmaster-swap-${safeVersion}.sh`);
    fs.writeFileSync(script, MAC_SWAP, { mode: 0o755 });
    setTimeout(() => {
      spawnImpl("/bin/sh", [script, String(pid), appPath, path.join(stage, found)], { detached: true, stdio: "ignore" }).unref();
      setTimeout(quit, 500);
    }, delayMs);
    return { installing: version, method: "macapp" };
  }
  return { error: `unknown updater ${kind}` };
}

module.exports = { updaterKind, macAppPath, sha256File, downloadVerified, applyUpdate, MAC_SWAP };
