import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { Rule, resolve, parseLocal, localCompare, localTimeIn, weekday } from "../src/schedule";

const vectors = JSON.parse(readFileSync(new URL("../../protocol/test-vectors/schedule.json", import.meta.url), "utf8"));

for (const c of vectors.cases) {
  test(`vector: ${c.name}`, () => {
    const rules = c.schedules.map((s: any) => new Rule(s));
    const hol = new Set<string>(c.holidays || []);
    const manual = c.manual || {};
    for (const chk of c.checks) {
      const at = parseLocal(chk.at);
      const manualActive = manual.state ? (!manual.until || localCompare(at, parseLocal(manual.until)) < 0) : false;
      const res = resolve(rules, at, hol, { manualState: manual.state, manualActive, fallbackPlaylistId: c.fallback_playlist_id ?? null, conditions: chk.conditions, takeover: chk.takeover ?? null });
      assert.deepEqual(res, chk.expect, chk.at);
    }
  });
}

test("weekday Monday=0", () => {
  assert.equal(weekday("2026-12-07"), 0);
  assert.equal(weekday("2026-12-13"), 6);
});

test("localTimeIn Australia/Brisbane (UTC+10, no DST)", () => {
  const t = localTimeIn(Date.UTC(2026, 11, 7, 22, 30, 15), "Australia/Brisbane");
  assert.equal(t.date, "2026-12-08");
  assert.equal(Math.floor(t.minutes), 8 * 60 + 30);
  assert.equal(t.seconds, 15);
});
