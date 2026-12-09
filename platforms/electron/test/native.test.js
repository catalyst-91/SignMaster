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

test("lists only private IPv4 addresses for sharing", () => {
  const ifaces = { eth0: [{ family: "IPv4", address: "192.168.1.20", internal: false }, { family: "IPv6", address: "fe80::1", internal: false }],
    lo: [{ family: "IPv4", address: "127.0.0.1", internal: true }], wan: [{ family: "IPv4", address: "203.0.113.9", internal: false }],
    vpn: [{ family: 4, address: "10.8.0.2", internal: false }, { family: "IPv4", address: "172.20.1.1", internal: false }] };
  assert.deepEqual(n.lanAddresses(ifaces), ["192.168.1.20", "10.8.0.2", "172.20.1.1"]);
});

test("peer server shares cached files only with the site key, in ranges", async () => {
  const file = Buffer.alloc(10 * 1024 * 1024 + 5);
  for (let i = 0; i < file.length; i++) file[i] = i % 251;
  const sha = require("crypto").createHash("sha256").update(file).digest("hex");
  const srv = await n.createPeerServer({ port: 0, host: "127.0.0.1", key: "site-key-1",
    read: async (h, s, e) => (h === sha ? { size: file.length, data: file.subarray(s, e + 1) } : null) });
  const base = `http://127.0.0.1:${srv.port}/sm-peer/v1/blob/`;
  try {
    const a = await n.peerFetch(base + sha, "site-key-1", 0, 4 * 1024 * 1024 - 1);
    assert.equal(a.status, 206);
    assert.ok(Buffer.from(a.data).equals(file.subarray(0, 4 * 1024 * 1024)));
    const tail = await n.peerFetch(base + sha, "site-key-1", 8 * 1024 * 1024, file.length - 1);
    assert.equal(tail.status, 206);
    assert.ok(Buffer.from(tail.data).equals(file.subarray(8 * 1024 * 1024)));
    assert.equal((await n.peerFetch(base + sha, "wrong-key-0", 0, 10)).status, 403);
    assert.equal((await n.peerFetch(base + "0".repeat(64), "site-key-1", 0, 10)).status, 404);
    assert.equal((await n.peerFetch(`http://127.0.0.1:${srv.port}/etc/passwd`, "site-key-1", 0, 10)).status, 404);
    srv.setKey("site-key-2");
    assert.equal((await n.peerFetch(base + sha, "site-key-1", 0, 10)).status, 403);
    assert.equal((await n.peerFetch(base + sha, "site-key-2", 0, 10)).status, 206);
  } finally {
    await srv.close();
  }
});

test("macOS hardware UUID is read from ioreg", () => {
  const out = `+-o J316sAP  <class IOPlatformExpertDevice>\n    {\n      "IOPlatformSerialNumber" = "C02XXXX"\n      "IOPlatformUUID" = "1A2B3C4D-1111-2222-3333-444455556666"\n    }`;
  assert.equal(n.parseIoregUuid(out), "1A2B3C4D-1111-2222-3333-444455556666");
  assert.equal(n.parseIoregUuid("nothing here"), null);
});
