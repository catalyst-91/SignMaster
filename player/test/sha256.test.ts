import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import { Sha256, sha256Hex } from "../src/sha256.ts";

test("matches node crypto for many sizes and chunkings", () => {
  for (const size of [0, 1, 55, 56, 63, 64, 65, 119, 120, 1000, 100_000]) {
    const data = new Uint8Array(randomBytes(size));
    const expect = createHash("sha256").update(data).digest("hex");
    assert.equal(sha256Hex(data), expect, `size ${size}`);
    const h = new Sha256();
    for (let i = 0; i < size; i += 37) h.update(data.subarray(i, i + 37));
    assert.equal(h.hex(), expect, `chunked ${size}`);
  }
});
