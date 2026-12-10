import { test } from "node:test";
import assert from "node:assert/strict";

// localStorage for the settings helpers (node has none)
const mem = new Map<string, string>();
(globalThis as any).localStorage = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v), removeItem: (k: string) => mem.delete(k) };

import { adoptServer, effective, geometry, loadLocal, pinHash, saveLocal, serverList, type Effective } from "../src/local";
import { Api, AuthError, PRIMARY_RETRY_MS } from "../src/api";

const base: Effective = { orientation: "landscape", fit: "fit", custom: { x: 0, y: 0, scale: 1 }, safe: { top: 0, right: 0, bottom: 0, left: 0 }, textScale: 1, resolution: null };

/** Where content point (x, y) lands on the output, following the CSS transform geometry() builds. */
function project(g: ReturnType<typeof geometry>, W: number, H: number, x: number, y: number): [number, number] {
  const cx = g.box.x + x * g.sx, cy = g.box.y + y * g.sy;
  const r = g.rot;
  const [rx, ry] = r === 90 ? [-cy, cx] : r === 180 ? [-cx, -cy] : r === 270 ? [cy, -cx] : [cx, cy];
  const tx = r === 90 || r === 180 ? W : 0, ty = r === 180 || r === 270 ? H : 0;
  return [Math.round(rx + tx), Math.round(ry + ty)];
}

test("every orientation fills a 1920x1080 output and puts content top-left where a viewer expects it", () => {
  const W = 1920, H = 1080;
  const expectTopLeft: Record<string, [number, number]> = { landscape: [0, 0], portrait: [W, 0], landscape_flipped: [W, H], portrait_flipped: [0, H] };
  for (const o of ["landscape", "portrait", "landscape_flipped", "portrait_flipped"] as const) {
    const g = geometry(W, H, { ...base, orientation: o });
    const swap = o.startsWith("portrait");
    assert.deepEqual([g.width, g.height], swap ? [H, W] : [W, H], o);
    assert.deepEqual(project(g, W, H, 0, 0), expectTopLeft[o], o);
    // the far corner lands on the opposite output corner: nothing off screen, no bars
    const [fx, fy] = project(g, W, H, g.width, g.height);
    assert.deepEqual([fx, fy], [W - expectTopLeft[o][0], H - expectTopLeft[o][1]], o);
  }
});

test("fit, fill, stretch and custom with a 16:9 resolution on a 4:3 output", () => {
  const W = 1024, H = 768, e = { ...base, resolution: "1920x1080" };
  const fit = geometry(W, H, { ...e, fit: "fit" });
  assert.equal(fit.sx, fit.sy);
  assert.ok(Math.abs(fit.box.w - 1024) < 0.01 && fit.box.h < 768, "letterboxed");
  assert.ok(Math.abs(fit.box.y - (768 - fit.box.h) / 2) < 0.01, "bars split top and bottom");
  const fill = geometry(W, H, { ...e, fit: "fill" });
  assert.ok(Math.abs(fill.box.h - 768) < 0.01 && fill.box.w > 1024, "cropped left and right");
  const st = geometry(W, H, { ...e, fit: "stretch" });
  assert.ok(Math.abs(st.box.w - 1024) < 0.01 && Math.abs(st.box.h - 768) < 0.01 && st.sx !== st.sy);
  const cu = geometry(W, H, { ...e, fit: "custom", custom: { x: 10, y: -5, scale: 0.5 } });
  assert.ok(Math.abs(cu.box.w - fit.box.w / 2) < 0.01);
  assert.ok(Math.abs(cu.box.x - ((1024 - cu.box.w) / 2 + 102.4)) < 0.01, "moved 10% right");
  assert.ok(Math.abs(cu.box.y - ((768 - cu.box.h) / 2 - 38.4)) < 0.01, "moved 5% up");
});

test("safe area keeps content inside the insets, in every orientation", () => {
  const W = 1920, H = 1080;
  for (const o of ["landscape", "portrait", "landscape_flipped", "portrait_flipped"] as const) {
    for (const fit of ["fit", "stretch"] as const) {
      const g = geometry(W, H, { ...base, orientation: o, fit, safe: { top: 5, right: 10, bottom: 5, left: 10 } });
      const pts = [project(g, W, H, 0, 0), project(g, W, H, g.width, g.height)];
      const swap = o.startsWith("portrait");
      const aw = swap ? H : W, ah = swap ? W : H;
      // in content coordinates the box sits within the insets
      assert.ok(g.box.x >= aw * 0.1 - 0.01 && g.box.x + g.box.w <= aw * 0.9 + 0.01, `${o} ${fit} x`);
      assert.ok(g.box.y >= ah * 0.05 - 0.01 && g.box.y + g.box.h <= ah * 0.95 + 0.01, `${o} ${fit} y`);
      for (const [x, y] of pts) assert.ok(x >= 0 && x <= W && y >= 0 && y <= H, `${o} ${fit} on screen`);
    }
  }
});

test("precedence: on-screen beats dashboard unless locked; bad values fall back", () => {
  const server = { orientation: "portrait", resolution_override: "1280x720" };
  assert.equal(effective(server, {}, false).orientation, "portrait");
  assert.equal(effective(server, { orientation: "landscape_flipped" }, false).orientation, "landscape_flipped");
  assert.equal(effective(server, { orientation: "landscape_flipped" }, true).orientation, "portrait");
  assert.equal(effective(server, {}, false).resolution, "1280x720");
  assert.equal(effective(server, { resolution: "" }, false).resolution, "1280x720");
  assert.equal(effective(server, { resolution: "3840x2160" }, false).resolution, "3840x2160");
  assert.equal(effective({ orientation: "sideways" }, {}, false).orientation, "landscape");
  assert.equal(effective(undefined, { text_scale: 1.5 }, false).textScale, 1.5);
});

test("a dashboard push applies once per revision; a replacement device adopts the backup", () => {
  mem.clear();
  assert.equal(adoptServer({ locked: false, pin_hash: "", push: null, backup: { orientation: "landscape_flipped" } }), true);
  assert.equal(loadLocal().orientation, "landscape_flipped");
  // has its own settings now: a backup doesn't overwrite them
  saveLocal({ orientation: "portrait" });
  assert.equal(adoptServer({ locked: false, pin_hash: "", push: null, backup: { orientation: "landscape" } }), false);
  const push = { rev: 3, settings: { fit: "fill" as const } };
  assert.equal(adoptServer({ locked: true, pin_hash: "", push, backup: null }), true);
  assert.deepEqual(loadLocal(), { orientation: "portrait", fit: "fill" });
  saveLocal({ orientation: "portrait", fit: "fit" });  // installer changes it afterwards
  assert.equal(adoptServer({ locked: false, pin_hash: "", push, backup: null }), false);  // same push isn't re-applied
  assert.equal(loadLocal().fit, "fit");
});

test("PIN hash matches the server's", () => {
  // signmaster.fleet.pin_hash("2468")
  assert.equal(pinHash("2468"), "de5bc6f9c5bc9e1db063709b5e242719e1177469173c49f7d4a05fe4335a697f");
});

test("server list: chosen profile, else assigned, then the setup address", () => {
  const sv = { profile_id: 1, urls: ["http://a:8080", "http://b:8080/"], profiles: [{ id: 1, urls: ["http://a:8080", "http://b:8080"] }, { id: 2, urls: ["https://cloud.example"] }] };
  assert.deepEqual(serverList("http://setup", sv), ["http://a:8080", "http://b:8080", "http://setup"]);
  assert.deepEqual(serverList("http://a:8080/", sv), ["http://a:8080", "http://b:8080"]);
  assert.deepEqual(serverList("http://setup", sv, 2), ["https://cloud.example", "http://setup"]);
  assert.deepEqual(serverList("http://setup", null), ["http://setup"]);
});

test("failover: moves to the secondary when the primary is down, back to the primary later; a secondary's 401 doesn't unpair", async () => {
  mem.clear();
  const down = new Set<string>(["http://a"]);
  const unknown = new Set<string>();
  const calls: string[] = [];
  (globalThis as any).fetch = async (url: string) => {
    const b = url.slice(0, url.indexOf("/", 8));
    calls.push(b);
    if (down.has(b)) throw new TypeError("network down");
    return { status: unknown.has(b) ? 401 : 200, ok: !unknown.has(b) } as any;
  };
  const api = new Api("http://a", "tok");
  api.setBases(["http://a", "http://b"]);
  let switched = "";
  api.onSwitch = (b) => { switched = b; };
  const r = await api.request("/x");
  assert.equal(r.status, 200);
  assert.equal(api.base, "http://b");
  assert.equal(switched, "http://b");
  assert.equal(mem.get("sm.server_in_use"), "http://b");  // a restart while the primary is down starts on b
  calls.length = 0;
  await api.request("/x");
  assert.deepEqual(calls, ["http://b"]);  // stays put
  // after the retry interval the primary is tried first again
  down.clear();
  (api as any).lastPrimaryTry = Date.now() - PRIMARY_RETRY_MS - 1;
  await api.request("/x");
  assert.equal(api.base, "http://a");
  assert.equal(api.onPrimary, true);
  // primary down, secondary doesn't know this player: an error, not a revocation
  down.add("http://a"); unknown.add("http://b");
  await assert.rejects(api.request("/x"), (e: any) => !(e instanceof AuthError));
  // the primary itself rejecting the credential is a real revocation
  down.clear(); unknown.clear(); unknown.add("http://a");
  await assert.rejects(api.request("/x"), (e: any) => e instanceof AuthError);
});
