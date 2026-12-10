import { test } from "node:test";
import assert from "node:assert/strict";

import { ambientActive, ambientMayRun, detectSwipe, parsePhrase, swipeCommand } from "../src/controls";

test("spoken phrases become commands; conversation doesn't", () => {
  assert.equal(parsePhrase("Next"), "next");
  assert.equal(parsePhrase("skip this one"), "next");
  assert.equal(parsePhrase("go back"), "back");
  assert.equal(parsePhrase("Previous!"), "back");
  assert.equal(parsePhrase("I need help"), "help");
  assert.equal(parsePhrase("call staff please"), "help");
  assert.equal(parsePhrase("help, go back"), "help"); // help wins
  assert.equal(parsePhrase("start over"), "home");
  assert.equal(parsePhrase("weiter"), "next");
  assert.equal(parsePhrase("what time does the next bus leave from the station on main street"), null); // too long
  assert.equal(parsePhrase("nice weather"), null);
  assert.equal(parsePhrase(""), null);
});

test("swipes: far, fast and mostly one way", () => {
  assert.equal(detectSwipe(500, 300, 200, 310, 250), "left");
  assert.equal(detectSwipe(200, 300, 500, 290, 250), "right");
  assert.equal(detectSwipe(300, 600, 310, 300, 300), "up");
  assert.equal(detectSwipe(300, 300, 320, 310, 100), null); // a tap
  assert.equal(detectSwipe(500, 300, 200, 300, 1500), null); // a slow drag
  assert.equal(detectSwipe(300, 300, 450, 450, 200), null); // diagonal
  assert.equal(swipeCommand("left"), "next");
  assert.equal(swipeCommand("right"), "back");
  assert.equal(swipeCommand("up"), "help");
  assert.equal(swipeCommand("down"), null);
});

test("ambient mode: hours, days, condition and what it may replace", () => {
  const a = { hours: ["22:00", "06:00"] as [string, string], content: { type: "playlist", id: 4 }, dim: 0.5 };
  const mon = (h: number) => ({ date: "2026-12-07", minutes: h * 60 });
  assert.equal(ambientActive(a, mon(23), {}), true);
  assert.equal(ambientActive(a, mon(3), {}), true);
  assert.equal(ambientActive(a, mon(12), {}), false);
  assert.equal(ambientActive({ ...a, days: "67" }, mon(23), {}), false); // Monday isn't a weekend day
  const quiet = { content: { type: "layout", id: 1 }, condition_id: 9 };
  assert.equal(ambientActive(quiet, mon(12), { "9": true }), true);
  assert.equal(ambientActive(quiet, mon(12), { "9": false }), false);
  assert.equal(ambientActive(quiet, mon(12), {}), false);
  assert.equal(ambientActive(null, mon(12), {}), false);
  assert.equal(ambientMayRun("schedule", "ACTIVE", false), true);
  assert.equal(ambientMayRun("idle", "ACTIVE", false), true);
  for (const s of ["emergency", "takeover", "manual"]) assert.equal(ambientMayRun(s, "ACTIVE", false), false);
  assert.equal(ambientMayRun("schedule", "ACTIVE", true), false); // someone is using the screen
  assert.equal(ambientMayRun("schedule", "DISPLAY_OFF", false), false);
});
