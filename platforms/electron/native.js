// Operating-system helpers for the Electron player. Kept free of Electron imports so they can be
// unit-tested with plain Node. Every function reports honestly when the OS can't do something.
"use strict";
const os = require("os");
const fs = require("fs");
const path = require("path");
const dgram = require("dgram");
const { execFile } = require("child_process");

function run(cmd, args, timeout = 8000) {
  return new Promise((resolve) => {
    execFile(cmd, args, { timeout, windowsHide: true }, (err, stdout, stderr) =>
      resolve({ ok: !err, stdout: String(stdout || ""), stderr: String(stderr || ""), code: err ? err.code : 0 }));
  });
}

/** Best stable identifier: machine-id on Linux, MachineGuid on Windows, else the first MAC address. */
async function machineId() {
  if (process.platform === "linux") {
    for (const f of ["/etc/machine-id", "/var/lib/dbus/machine-id"]) {
      try { const v = fs.readFileSync(f, "utf8").trim(); if (v) return v; } catch { /* next */ }
    }
  }
  if (process.platform === "win32") {
    const r = await run("reg", ["query", "HKLM\\SOFTWARE\\Microsoft\\Cryptography", "/v", "MachineGuid"]);
    const m = r.stdout.match(/MachineGuid\s+REG_SZ\s+([\w-]+)/i);
    if (m) return m[1];
  }
  for (const list of Object.values(os.networkInterfaces())) {
    for (const n of list || []) if (!n.internal && n.mac && n.mac !== "00:00:00:00:00:00") return n.mac;
  }
  return os.hostname();
}

async function storage(dir) {
  try {
    const s = await fs.promises.statfs(dir);
    return { total: s.blocks * s.bsize, free: s.bavail * s.bsize };
  } catch { return {}; }
}

// ------------------------------------------------------------------ audio
const PATTERNS = {
  hdmi: /hdmi|displayport|\bdp\b|display audio|nvidia high definition|intel.*display/i,
  analog: /analog|headphone|line[- ]?out|speaker|3\.5|built-in audio|realtek/i,
  spdif: /s\/?pdif|iec958|optical|toslink|digital output/i,
  usb: /usb/i,
};

/** Parse `pactl list short sinks` output into [{name, description}]. */
function parsePactlSinks(text) {
  return text.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const cols = l.split("\t");
    return { index: cols[0], name: cols[1] || "", description: cols[1] || "" };
  });
}

/** Choose the sink for an output kind; HDMI sinks are also matched by PulseAudio's "hdmi-stereo" profile names. */
function pickSink(sinks, output) {
  const re = PATTERNS[output];
  if (!re) return null;
  return sinks.find((s) => re.test(s.name) || re.test(s.description)) || null;
}

async function linuxAudioOutputs() {
  const r = await run("pactl", ["list", "short", "sinks"]);
  if (!r.ok) return [];
  const sinks = parsePactlSinks(r.stdout);
  return ["hdmi", "analog", "spdif", "usb"].filter((k) => pickSink(sinks, k));
}

/**
 * Route all sound to an output. Linux uses PulseAudio/PipeWire (pactl): sets the default sink and
 * moves playing streams. Windows has no built-in command-line switch, so the call returns false and
 * the player falls back to choosing the device by name inside Chromium (setSinkId).
 */
async function setAudioOutput(output) {
  if (process.platform !== "linux") return false;
  if (output === "auto") return "auto";
  if (output === "none") {
    const r = await run("pactl", ["set-sink-mute", "@DEFAULT_SINK@", "1"]);
    return r.ok ? "none" : false;
  }
  const list = await run("pactl", ["list", "short", "sinks"]);
  if (!list.ok) return false;
  const sink = pickSink(parsePactlSinks(list.stdout), output);
  if (!sink) return false;
  const set = await run("pactl", ["set-default-sink", sink.name]);
  if (!set.ok) return false;
  await run("pactl", ["set-sink-mute", sink.name, "0"]);
  const inputs = await run("pactl", ["list", "short", "sink-inputs"]);
  for (const line of inputs.stdout.split("\n").filter(Boolean)) {
    await run("pactl", ["move-sink-input", line.split("\t")[0], sink.name]);
  }
  return output;
}

// ------------------------------------------------------------------ display power
/**
 * Turn the display signal off or on. Linux: xset DPMS (X11), wlr-randr (wlroots Wayland) or
 * vcgencmd (Raspberry Pi). Windows: broadcasts SC_MONITORPOWER; any input wakes the screen, so this
 * is "requested", not confirmed. HDMI-CEC control of the TV itself needs cec-client (Linux) and is tried first.
 */
async function setDisplayPower(on) {
  if (process.platform === "linux") {
    const cec = await run("sh", ["-c", `echo '${on ? "on 0" : "standby 0"}' | cec-client -s -d 1`]);
    if (cec.ok && /opening a connection/i.test(cec.stdout)) return "requested";
    if (process.env.WAYLAND_DISPLAY) {
      const outs = await run("wlr-randr", []);
      const name = (outs.stdout.match(/^(\S+)/m) || [])[1];
      if (name && (await run("wlr-randr", ["--output", name, on ? "--on" : "--off"])).ok) return "confirmed";
    }
    if ((await run("xset", ["dpms", "force", on ? "on" : "off"])).ok) return "requested";
    if ((await run("vcgencmd", ["display_power", on ? "1" : "0"])).ok) return "confirmed";
    return "unsupported";
  }
  if (process.platform === "win32") {
    const lparam = on ? -1 : 2;
    const ps = `Add-Type -Name M -Namespace W -MemberDefinition '[DllImport("user32.dll")] public static extern int SendMessage(int h,int m,int w,int l);'; [W.M]::SendMessage(0xffff,0x0112,0xF170,${lparam})`;
    return (await run("powershell", ["-NoProfile", "-NonInteractive", "-Command", ps])).ok ? "requested" : "unsupported";
  }
  return "unsupported";
}

async function reboot() {
  if (process.platform === "win32") return run("shutdown", ["/r", "/t", "5", "/c", "Signmaster restart"]);
  return run("systemctl", ["reboot"]);
}

// ------------------------------------------------------------------ discovery
/** Broadcast SIGNMASTER_DISCOVER on UDP 8089 and collect server replies. */
function discover(timeoutMs = 3000, port = 8089, address = "255.255.255.255") {
  return new Promise((resolve) => {
    const found = new Map();
    const sock = dgram.createSocket({ type: "udp4", reuseAddr: true });
    const done = () => { try { sock.close(); } catch { /* closed */ } resolve([...found.values()]); };
    sock.on("error", done);
    sock.on("message", (msg, rinfo) => {
      try {
        const d = JSON.parse(String(msg));
        const host = d.host || rinfo.address;
        const scheme = d.scheme || "http";
        found.set(`${scheme}://${host}:${d.port}`, { host, port: Number(d.port), scheme, name: d.name, version: d.version });
      } catch { /* not ours */ }
    });
    sock.bind(() => {
      sock.setBroadcast(true);
      const msg = Buffer.from("SIGNMASTER_DISCOVER");
      sock.send(msg, port, address);
      setTimeout(done, timeoutMs);
    });
  });
}

/** Provisioning file: {"server": "https://...", "enrollment_key": "sme_..."}; also SIGNMASTER_SERVER / SIGNMASTER_ENROLLMENT_KEY. */
function loadConfig(userData) {
  const places = [path.join(userData, "signmaster.json"),
    process.platform === "win32" ? path.join(process.env.ProgramData || "C:\\ProgramData", "SIGNMASTER", "player.json") : "/etc/signmaster/player.json"];
  let cfg = {};
  for (const p of places) {
    try { cfg = { ...JSON.parse(fs.readFileSync(p, "utf8")), ...cfg }; } catch { /* missing */ }
  }
  if (process.env.SIGNMASTER_SERVER) cfg.server = process.env.SIGNMASTER_SERVER;
  if (process.env.SIGNMASTER_ENROLLMENT_KEY) cfg.enrollment_key = process.env.SIGNMASTER_ENROLLMENT_KEY;
  return cfg;
}

module.exports = { machineId, storage, parsePactlSinks, pickSink, linuxAudioOutputs, setAudioOutput, setDisplayPower, reboot, discover, loadConfig, run };
