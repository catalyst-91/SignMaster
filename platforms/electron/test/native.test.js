"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const n = require("../native");

const PACTL = "0\talsa_output.pci-0000_00_1f.3.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tSUSPENDED\n" +
  "1\talsa_output.pci-0000_01_00.1.hdmi-stereo-extra1\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n" +
  "2\talsa_output.usb-Generic_USB_Audio-00.iec958-stereo\tPipeWire\ts32le 2ch 48000Hz\tIDLE\n";

test("parses pactl sinks and picks each output kind", () => {
  const sinks = n.parsePactlSinks(PACTL);
  assert.equal(sinks.length, 3);
  assert.match(n.pickSink(sinks, "hdmi").name, /hdmi-stereo/);
  assert.match(n.pickSink(sinks, "analog").name, /analog-stereo/);
  assert.match(n.pickSink(sinks, "spdif").name, /iec958/);
  assert.match(n.pickSink(sinks, "usb").name, /usb-Generic/);
  assert.equal(n.pickSink(sinks, "nope"), null);
});

test("loads provisioning file and environment overrides", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "smcfg-"));
  fs.writeFileSync(path.join(dir, "signmaster.json"), JSON.stringify({ server: "https://a.example", enrollment_key: "sme_x" }));
  assert.deepEqual(n.loadConfig(dir), { server: "https://a.example", enrollment_key: "sme_x" });
  process.env.SIGNMASTER_SERVER = "https://b.example";
  assert.equal(n.loadConfig(dir).server, "https://b.example");
  delete process.env.SIGNMASTER_SERVER;
});

test("reports storage and a machine id", async () => {
  const s = await n.storage(os.tmpdir());
  assert.ok(s.total > 0 && s.free >= 0);
  assert.ok((await n.machineId()).length > 3);
});

test("discovery returns server replies from the LAN responder", async () => {
  const dgram = require("dgram");
  const srv = dgram.createSocket({ type: "udp4", reuseAddr: true });
  await new Promise((r) => srv.bind(18089, r));
  srv.on("message", (m, r) => { if (String(m) === "SIGNMASTER_DISCOVER") srv.send(JSON.stringify({ port: 8080, version: "0.1.0", name: "HQ" }), r.port, r.address); });
  const found = await n.discover(500, 18089, "127.0.0.1");
  srv.close();
  assert.equal(found.length, 1);
  assert.equal(found[0].port, 8080);
  assert.equal(found[0].host, "127.0.0.1");
});
