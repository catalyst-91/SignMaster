"use strict";
const test = require("node:test");
const assert = require("node:assert");
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const u = require("../updater");

const DATA = Buffer.from("new player build");
const SHA = crypto.createHash("sha256").update(DATA).digest("hex");
const fakeFetch = (body = DATA, status = 200) => async () => new Response(status === 200 ? body : null, { status });
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "smupd-"));

test("only packaged Windows and AppImage copies update themselves", () => {
  assert.equal(u.updaterKind({ platform: "win32", isPackaged: true }), "nsis");
  assert.equal(u.updaterKind({ platform: "linux", isPackaged: true, env: { APPIMAGE: "/opt/p.AppImage" } }), "appimage");
  assert.equal(u.updaterKind({ platform: "linux", isPackaged: true, env: {} }), null); // .deb
  assert.equal(u.updaterKind({ platform: "win32", isPackaged: false }), null);
});

test("downloads are kept only when the checksum matches", async () => {
  const d = tmp();
  const ok = path.join(d, "ok.bin");
  await u.downloadVerified("http://server/f", SHA, ok, { fetchImpl: fakeFetch() });
  assert.deepEqual(fs.readFileSync(ok), DATA);
  const bad = path.join(d, "bad.bin");
  await assert.rejects(u.downloadVerified("http://server/f", SHA, bad, { fetchImpl: fakeFetch(Buffer.from("tampered")) }), /checksum/);
  assert.ok(!fs.existsSync(bad) && !fs.existsSync(bad + ".part"));
  await assert.rejects(u.downloadVerified("http://server/f", "", bad, { fetchImpl: fakeFetch() }), /checksum/);
  await assert.rejects(u.downloadVerified("file:///etc/passwd", SHA, bad, { fetchImpl: fakeFetch() }), /URL/);
  await assert.rejects(u.downloadVerified("http://server/f", SHA, bad, { fetchImpl: fakeFetch(null, 404) }), /404/);
});

test("Windows: runs the verified installer silently, then quits", async () => {
  const d = tmp();
  const spawned = [];
  let quit = 0;
  const r = await u.applyUpdate({ url: "http://server/x.exe", sha256: SHA, version: "2.0.0", kind: "nsis", tmpdir: d,
    fetchImpl: fakeFetch(), spawnImpl: (f, a) => { spawned.push([f, a]); return { unref() {} }; },
    quit: () => quit++, relaunch: () => {}, delayMs: 0 });
  assert.deepEqual(r, { installing: "2.0.0", method: "nsis" });
  await new Promise((res) => setTimeout(res, 1700));
  assert.equal(spawned.length, 1);
  assert.equal(spawned[0][0], path.join(d, "SignmasterPlayer-Setup-2.0.0.exe"));
  assert.deepEqual(spawned[0][1], ["/S", "--force-run"]);
  assert.equal(quit, 1);
});

test("AppImage: replaces the file in place and relaunches it", async () => {
  const d = tmp();
  const app = path.join(d, "signmaster-player.AppImage");
  fs.writeFileSync(app, "old");
  let relaunched = null, quit = 0;
  const r = await u.applyUpdate({ url: "http://server/p.AppImage", sha256: SHA, version: "2.0.0", kind: "appimage",
    env: { APPIMAGE: app }, fetchImpl: fakeFetch(), quit: () => quit++, relaunch: (o) => { relaunched = o; }, delayMs: 0 });
  assert.equal(r.method, "appimage");
  assert.deepEqual(fs.readFileSync(app), DATA);
  if (process.platform !== "win32") assert.ok(fs.statSync(app).mode & 0o100); // no execute bit on Windows
  await new Promise((res) => setTimeout(res, 20));
  assert.deepEqual(relaunched, { execPath: app });
  assert.equal(quit, 1);
});

test("a tampered AppImage leaves the installed one untouched", async () => {
  const d = tmp();
  const app = path.join(d, "p.AppImage");
  fs.writeFileSync(app, "old");
  await assert.rejects(u.applyUpdate({ url: "http://server/p", sha256: SHA, kind: "appimage", env: { APPIMAGE: app },
    fetchImpl: fakeFetch(Buffer.from("evil")), quit() {}, relaunch() {} }), /checksum/);
  assert.equal(fs.readFileSync(app, "utf8"), "old");
});

test("installs that cannot self-update say so", async () => {
  const r = await u.applyUpdate({ url: "http://s/x", sha256: SHA, kind: null });
  assert.match(r.error, /cannot update itself/);
});
