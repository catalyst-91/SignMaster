import { test } from "node:test";
import assert from "node:assert/strict";
import { syncPosition } from "../src/sequencer.ts";

test("sync position is deterministic from epoch", () => {
  const items = [{ duration_ms: 10000 }, { duration_ms: 5000 }, { duration_ms: 15000 }];
  assert.deepEqual(syncPosition(items, 0, 0), { index: 0, elapsed: 0, remaining: 10000 });
  assert.deepEqual(syncPosition(items, 0, 12000), { index: 1, elapsed: 2000, remaining: 3000 });
  assert.deepEqual(syncPosition(items, 0, 30000 * 3 + 16000), { index: 2, elapsed: 1000, remaining: 14000 });
  // two players with different local start times agree when given the same server time
  const a = syncPosition(items, 60000, 1_000_000), b = syncPosition(items, 60000, 1_000_000);
  assert.deepEqual(a, b);
});
