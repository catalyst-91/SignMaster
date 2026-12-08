import { test } from "node:test";
import assert from "node:assert/strict";
import { parseLocal, resolve, Rule } from "../src/schedule";
import { QUOTES, quoteFor } from "../src/quotes";

test("fallback content of any type is used when nothing is scheduled", () => {
  const t = parseLocal("2026-12-08T10:00");
  const r = resolve([], t, new Set(), { fallback: { type: "layout", id: 7 }, fallbackPlaylistId: 3 });
  assert.equal(r.source, "fallback");
  assert.equal(r.content_type, "layout");
  assert.equal(r.content_id, 7);
  const p = resolve([], t, new Set(), { fallbackPlaylistId: 3 });
  assert.equal(p.content_type, "playlist");
  assert.equal(resolve([], t, new Set(), {}).source, "idle");
});

test("scheduled content beats fallback", () => {
  const rule = new Rule({ id: 1, content_type: "media", content_id: 5, start_date: null, end_date: null, start_time: "00:00",
    end_time: "23:59", days: "0123456", priority: 0, is_emergency: false, specificity: 0, seq: 1 } as any);
  const r = resolve([rule], parseLocal("2026-12-08T10:00"), new Set(), { fallback: { type: "layout", id: 7 } });
  assert.equal(r.source, "schedule");
  assert.equal(r.content_type, "media");
});

test("quotes rotate deterministically and filter by tag", () => {
  assert.ok(QUOTES.length >= 40);
  assert.deepEqual(quoteFor(5), quoteFor(5 + QUOTES.length));
  assert.ok((quoteFor(1, QUOTES, "team").tags || []).includes("team"));
  assert.ok(quoteFor(-3).text.length > 0);
});
