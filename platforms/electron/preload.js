// Exposes window.signmasterNative to the player (see docs/PLAYER_PROTOCOL.md, "Native bridge").
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

const call = (name, ...args) => ipcRenderer.invoke("sm:" + name, ...args);
const boot = ipcRenderer.sendSync("sm:boot");

contextBridge.exposeInMainWorld("signmasterNative", {
  platform: boot.platform,
  deviceInfo: () => call("deviceInfo"),
  capabilities: () => boot.capabilities,
  setDisplayPower: (on) => call("setDisplayPower", !!on),
  reboot: () => call("reboot"),
  screenshot: () => call("screenshot"),
  storage: () => call("storage"),
  discover: (ms) => call("discover", ms),
  displayResolution: () => call("displayResolution"),
  setAudioOutput: boot.capabilities.audio_output_control === "native" ? (o) => call("setAudioOutput", o) : undefined,
  audioOutputs: () => call("audioOutputs"),
  updateApp: boot.capabilities.updater ? (url, sha256, version) => call("updateApp", url, sha256, version) : undefined,
  // Site-local sharing: serve this player's cache to other players at the site, and fetch from them.
  peerShare: boot.capabilities.peer_sharing ? (enabled, key) => call("peerShare", !!enabled, key || "") : undefined,
  peerFetch: boot.capabilities.peer_sharing ? (url, key, start, end) => call("peerFetch", url, key, start, end) : undefined,
  onPeerRead: boot.capabilities.peer_sharing ? (handler) => {
    ipcRenderer.removeAllListeners("sm:peerRead");
    ipcRenderer.on("sm:peerRead", async (_e, id, sha, start, end) => {
      let r = null;
      try { r = await handler(sha, start, end); } catch { r = null; }
      ipcRenderer.send("sm:peerReply", id, r);
    });
  } : undefined,
  airplay: boot.capabilities.airplay ? (enabled, name) => call("airplay", !!enabled, name || "") : undefined,
  /** Launch on startup: pass true/false to change it, nothing to read it. */
  setAutostart: (on) => call("autostart", typeof on === "boolean" ? on : undefined),
  serverUrl: () => boot.server || null,
  enrollmentKey: () => boot.enrollment_key || null,
});
