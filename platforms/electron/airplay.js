// Optional AirPlay receiver on Linux players, using UxPlay (https://github.com/FDH2/UxPlay) if it is installed.
// Staff turn it on per screen with guest screen sharing; iPhones, iPads and Macs on the same network then see
// the screen under its name in Screen Mirroring. Experimental: UxPlay is a separate open-source program and
// is not tested on real Apple devices as part of Signmaster's checks.
"use strict";
const { spawn: realSpawn, spawnSync } = require("node:child_process");

function findUxplay(platform = process.platform, which = (c) => spawnSync("which", [c], { encoding: "utf8" })) {
  if (platform !== "linux") return null;
  try { const r = which("uxplay"); return r.status === 0 && r.stdout.trim() ? r.stdout.trim() : null; } catch { return null; }
}

/** UxPlay's arguments: the screen's name (without the host name added), full screen. */
function uxplayArgs(name) {
  const clean = String(name || "Signmaster screen").replace(/[^\p{L}\p{N} ._'-]/gu, "").trim().slice(0, 50) || "Signmaster screen";
  return ["-n", clean, "-nh", "-fs"];
}

class AirPlayReceiver {
  constructor({ bin, spawn = realSpawn, log = () => {} } = {}) {
    this.bin = bin; this.spawn = spawn; this.log = log; this.child = null; this.name = ""; this.want = false;
  }

  /** Start, restart (new name) or stop the receiver. Returns whether it is running. */
  set(enabled, name) {
    if (!this.bin) return false;
    this.want = !!enabled;
    if (!enabled) { this.stop(); return false; }
    if (this.child && this.name === name) return true;
    this.stop();
    this.name = name;
    const child = this.spawn(this.bin, uxplayArgs(name), { stdio: "ignore" });
    this.child = child;
    child.on("exit", (code) => {
      if (this.child !== child) return;
      this.child = null;
      this.log(`AirPlay receiver stopped (exit ${code})`);
      // It quit by itself while still wanted: try again in a few seconds.
      if (this.want) setTimeout(() => { if (this.want && !this.child) this.set(true, this.name); }, 5000).unref?.();
    });
    child.on("error", (e) => this.log(`AirPlay receiver could not start: ${e.message}`));
    this.log(`AirPlay receiver on as "${name}"`);
    return true;
  }

  stop() {
    const c = this.child;
    this.child = null;
    if (c) { try { c.kill("SIGTERM"); } catch { /* already gone */ } }
  }
}

module.exports = { findUxplay, uxplayArgs, AirPlayReceiver };
