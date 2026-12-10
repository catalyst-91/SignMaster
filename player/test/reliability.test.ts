import { test } from "node:test";
import assert from "node:assert/strict";

import { blockedReason, deadmanTripped, isoWeekday, pixelShift, Quarantine, staggerMs } from "../src/reliability";
import { itemLive, type Manifest } from "../src/types";

test("blocked windows: days, hours and overnight spans", () => {
  const school = [{ hours: ["07:00", "17:00"] as [string, string], days: "12345", reason: "near a school" }];
  assert.equal(isoWeekday("2026-12-07"), 1); // Monday
  assert.equal(isoWeekday("2026-12-13"), 7); // Sunday
  assert.equal(blockedReason(school, { date: "2026-12-07", minutes: 8 * 60 }), "near a school");
  assert.equal(blockedReason(school, { date: "2026-12-07", minutes: 17 * 60 }), null); // end is exclusive
  assert.equal(blockedReason(school, { date: "2026-12-12", minutes: 8 * 60 }), null); // Saturday
  const night = [{ hours: ["22:00", "06:00"] as [string, string] }];
  assert.ok(blockedReason(night, { date: "2026-12-07", minutes: 23 * 60 }));
  assert.ok(blockedReason(night, { date: "2026-12-07", minutes: 60 }));
  assert.equal(blockedReason(night, { date: "2026-12-07", minutes: 12 * 60 }), null);
  assert.ok(blockedReason([{}], { date: "2026-12-07", minutes: 0 })); // no hours or days = always
});

test("items with blocked windows drop out of the loop on the player's own clock", () => {
  const man = { player: { timezone: "UTC" }, media: { "1": { id: 1, name: "beer.png" } }, layouts: {} } as unknown as Manifest;
  const it = { id: 1, type: "media" as const, ref: 1, duration_ms: 1000, transition: "fade", blocked: [{ hours: ["07:00", "17:00"] as [string, string] }] };
  assert.equal(itemLive(man, it, Date.UTC(2026, 11, 7, 9)), false);
  assert.equal(itemLive(man, it, Date.UTC(2026, 11, 7, 18)), true);
  assert.equal(itemLive(man, { ...it, blocked: undefined }, Date.UTC(2026, 11, 7, 9)), true);
});

test("pixel shift stays within the limit, moves one pixel per step, and is off by default", () => {
  assert.deepEqual(pixelShift(123456789, undefined), [0, 0]);
  assert.deepEqual(pixelShift(123456789, { enabled: false, px: 4 }), [0, 0]);
  const cfg = { enabled: true, px: 3, minutes: 1 };
  let prev = pixelShift(0, cfg);
  const seen = new Set<string>();
  for (let i = 1; i < 60; i++) {
    const p = pixelShift(i * 60000, cfg);
    assert.ok(Math.abs(p[0]) <= 3 && Math.abs(p[1]) <= 3);
    assert.ok(Math.abs(p[0] - prev[0]) + Math.abs(p[1] - prev[1]) <= 1, `step ${i} jumped`);
    seen.add(p.join(","));
    prev = p;
  }
  assert.equal(seen.size, 24); // walks the whole 3px square
});

test("startup stagger only delays screens that already have content", () => {
  const rel = { stagger_s: 120, stagger_delay_s: 47 };
  assert.equal(staggerMs(rel, true), 47000);
  assert.equal(staggerMs(rel, false), 0);
  assert.equal(staggerMs(undefined, true), 0);
  assert.equal(staggerMs({ stagger_s: 10, stagger_delay_s: 99 }, true), 10000); // never longer than the window
});

test("dead-man's switch", () => {
  const h = 3600000;
  assert.equal(deadmanTripped(0, 100 * h, { deadman_hours: 24 }), false); // never contacted: not tripped
  assert.equal(deadmanTripped(10 * h, 30 * h, { deadman_hours: 24 }), false);
  assert.equal(deadmanTripped(10 * h, 35 * h, { deadman_hours: 24 }), true);
  assert.equal(deadmanTripped(10 * h, 999 * h, { deadman_hours: 0 }), false); // off
  assert.equal(deadmanTripped(10 * h, 999 * h, undefined), false);
});

test("quarantine rolls back a version that fails repeatedly right after activation", () => {
  const q = new Quarantine({ enabled: true, errors: 3, window_s: 60 });
  q.watch("v2", 0);
  assert.equal(q.error(1000), false);
  assert.equal(q.error(2000), false);
  assert.equal(q.error(3000), true);
  assert.equal(q.error(4000), false); // only once
  q.watch("v3", 0);
  q.error(1000); q.error(2000);
  assert.equal(q.error(61000), false); // past the trial period: errors no longer count
  const off = new Quarantine({ enabled: false });
  off.watch("v4", 0);
  assert.equal([1, 2, 3, 4].some((t) => off.error(t)), false);
  assert.equal(new Quarantine().error(1), false); // nothing being watched
});
