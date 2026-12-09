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

test("only packaged Windows, AppImage and macOS app copies update themselves", () => {
  assert.equal(u.updaterKind({ platform: "win32", isPackaged: true }), "nsis");
  assert.equal(u.updaterKind({ platform: "linux", isPackaged: true, env: { APPIMAGE: "/opt/p.AppImage" } }), "appimage");
  assert.equal(u.updaterKind({ platform: "linux", isPackaged: true, env: {} }), null); // .deb
  assert.equal(u.updaterKind({ platform: "win32", isPackaged: false }), null);
  assert.equal(u.updaterKind({ platform: "darwin", isPackaged: true, execPath: "/Applications/Signmaster Player.app/Contents/MacOS/Signmaster Player" }), "macapp");
  assert.equal(u.updaterKind({ platform: "darwin", isPackaged: true, execPath: "/usr/local/bin/electron" }), null);
  assert.equal(u.macAppPath("/Applications/Signmaster Player.app/Contents/MacOS/Signmaster Player"), "/Applications/Signmaster Player.app");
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

function fakeMacApp() {
  const apps = tmp();
  const appPath = path.join(apps, "Signmaster Player.app");
  fs.mkdirSync(path.join(appPath, "Contents", "MacOS"), { recursive: true });
  fs.writeFileSync(path.join(appPath, "Contents", "version"), "old");
  return { apps, appPath, execPath: path.join(appPath, "Contents", "MacOS", "Signmaster Player") };
}

test("macOS: unpacks the verified zip beside the app and hands over to the swap script", async () => {
  const { apps, appPath, execPath } = fakeMacApp();
  const spawned = [];
  let quit = false;
  const runImpl = (cmd, args) => {
    assert.equal(cmd, "/usr/bin/ditto");
    assert.deepEqual(args.slice(0, 2), ["-x", "-k"]);
    assert.equal(crypto.createHash("sha256").update(fs.readFileSync(args[2])).digest("hex"), SHA);
    const app = path.join(args[3], "Signmaster Player.app", "Contents");
    fs.mkdirSync(app, { recursive: true });
    fs.writeFileSync(path.join(app, "version"), "new");
    return { status: 0 };
  };
  const r = await u.applyUpdate({ url: "http://server/mac.zip", sha256: SHA, version: "1.2.0", kind: "macapp", tmpdir: tmp(),
    fetchImpl: fakeFetch(), runImpl, execPath, pid: 4242, delayMs: 0, quit: () => { quit = true; },
    spawnImpl: (cmd, args, opts) => { spawned.push({ cmd, args, opts }); return { unref() {} }; } });
  assert.deepEqual(r, { installing: "1.2.0", method: "macapp" });
  await new Promise((res) => setTimeout(res, 700));
  assert.equal(spawned.length, 1);
  const { cmd, args, opts } = spawned[0];
  assert.equal(cmd, "/bin/sh");
  assert.equal(args[1], "4242");
  assert.equal(args[2], appPath);
  assert.ok(args[3].startsWith(path.join(apps, ".signmaster-update-")) && args[3].endsWith("Signmaster Player.app"));
  assert.ok(opts.detached);
  assert.equal(fs.readFileSync(args[0], "utf8"), u.MAC_SWAP);
  assert.ok(quit);
});

test("macOS swap script replaces the app and opens it once the old one has quit", { skip: process.platform === "win32" }, () => {
  const { apps, appPath } = fakeMacApp();
  const incoming = path.join(apps, ".signmaster-update-x", "Signmaster Player.app");
  fs.mkdirSync(path.join(incoming, "Contents"), { recursive: true });
  fs.writeFileSync(path.join(incoming, "Contents", "version"), "new");
  const bin = tmp();
  const opened = path.join(bin, "opened");
  fs.writeFileSync(path.join(bin, "open"), `#!/bin/sh\necho "$1" > "${opened}"\n`, { mode: 0o755 });
  fs.writeFileSync(path.join(bin, "xattr"), "#!/bin/sh\nexit 0\n", { mode: 0o755 });
  const script = path.join(bin, "swap.sh");
  fs.writeFileSync(script, u.MAC_SWAP, { mode: 0o755 });
  const r = require("child_process").spawnSync("/bin/sh", [script, "999999", appPath, incoming],
    { env: { ...process.env, PATH: `${bin}:${process.env.PATH}` }, encoding: "utf8" });
  assert.equal(r.status, 0, r.stderr);
  assert.equal(fs.readFileSync(path.join(appPath, "Contents", "version"), "utf8"), "new");
  assert.ok(!fs.existsSync(appPath + ".previous") && !fs.existsSync(incoming));
  assert.equal(fs.readFileSync(opened, "utf8").trim(), appPath);
});

test("macOS refuses to update from the disk image or an unwritable folder", async () => {
  const base = { url: "http://server/mac.zip", sha256: SHA, version: "1.2.0", kind: "macapp", fetchImpl: fakeFetch(), quit() {} };
  const r1 = await u.applyUpdate({ ...base, execPath: "/Volumes/Signmaster Player/Signmaster Player.app/Contents/MacOS/Signmaster Player" });
  assert.match(r1.error, /disk image/);
  const r2 = await u.applyUpdate({ ...base, execPath: "/nonexistent-dir/Signmaster Player.app/Contents/MacOS/Signmaster Player" });
  assert.match(r2.error, /can't write/);
});
