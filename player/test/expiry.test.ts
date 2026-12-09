import { test } from "node:test";
import assert from "node:assert/strict";
import { isExpired, itemLive } from "../src/types";

test("content stops at its expiry time, and items without one never expire", () => {
  const now = Date.UTC(2026, 11, 9, 12, 0);
  assert.equal(isExpired({ expires_ms: now }, now), true);
  assert.equal(isExpired({ expires_ms: now + 1 }, now), false);
  assert.equal(isExpired({ expires_ms: null }, now), false);
  assert.equal(isExpired({}, now), false);
  const man: any = { media: { "1": { id: 1, expires_ms: now - 1 }, "2": { id: 2 } }, layouts: { "5": { id: 5, expires_ms: now + 60000 } } };
  assert.equal(itemLive(man, { type: "media", ref: 1 } as any, now), false);
  assert.equal(itemLive(man, { type: "media", ref: 2 } as any, now), true);
  assert.equal(itemLive(man, { type: "layout", ref: 5 } as any, now), true);
  assert.equal(itemLive(man, { type: "layout", ref: 5 } as any, now + 60000), false);
  assert.equal(itemLive(man, { type: "layout", ref: 9 } as any, now), false); // missing
});
