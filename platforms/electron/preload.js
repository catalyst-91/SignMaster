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
  serverUrl: () => boot.server || null,
  enrollmentKey: () => boot.enrollment_key || null,
});
