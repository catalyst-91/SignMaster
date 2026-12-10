import { test } from "node:test";
import assert from "node:assert/strict";
import { ARROWS, ORIENT_DEG, contentArrow, doorBooking, inkFor, paginate, perPage, rotateArrow, wayfindingRows, type VenueEntry } from "../src/venue";

const e = (id: number, rooms: number[], s: number, en: number, show = s - 10, hide = en, name = "C"): VenueEntry =>
  ({ id, room_ids: rooms, start_ms: s, end_ms: en, show_ms: show, hide_ms: hide, client_name: name, start_label: "", end_label: "" });

test("room door: running booking, hand-over at the end time, display window", () => {
  const a = e(1, [1, 2], 100, 200), b = e(2, [1], 200, 300, 150);
  assert.equal(doorBooking([a, b], 1, 160)!.id, 1);
  assert.equal(doorBooking([a, b], 1, 200)!.id, 2);
  assert.equal(doorBooking([a, b], 2, 150)!.id, 1);
  assert.equal(doorBooking([a, b], 2, 250), null);
  assert.equal(doorBooking([a, b], 1, 95)!.id, 1);
  assert.equal(doorBooking([a, b], 1, 89), null);
});

test("wayfinding rows: one per room, sorted by start then room", () => {
  const rooms = { "1": { id: 1, name: "Banksia" }, "2": { id: 2, name: "Acacia" } };
  const rows = wayfindingRows([e(1, [1, 2], 100, 200), e(2, [1], 95, 300)], 96, rooms);
  assert.deepEqual(rows.map((r) => [r.id, r.room_name]), [[2, "Banksia"], [1, "Acacia"], [1, "Banksia"]]);
  assert.deepEqual(wayfindingRows([e(3, [9], 0, 500)], 100, rooms), []); // unknown rooms are left out
});

test("pagination keeps whole entries for every size", () => {
  for (let n = 0; n < 25; n++) for (let per = 1; per < 8; per++) {
    const pages = paginate(n, per);
    const covered: number[] = [];
    for (const [s, en] of pages) { assert.ok(en - s <= per); for (let i = s; i < en; i++) covered.push(i); }
    assert.deepEqual(covered, Array.from({ length: n }, (_, i) => i));
  }
  // entries per page follow the space: after a rotation or text-scale change the count is recalculated
  assert.equal(perPage(1080 - 200, 150), 5);
  assert.equal(perPage(1920 - 200, 150), 11);
  assert.equal(perPage(880, 150 * 1.5), 3);
  assert.equal(perPage(50, 150), 1);
});

test("arrows: every orientation and arrow combination points the stated way", () => {
  for (const mounted of Object.keys(ORIENT_DEG)) for (const arrow of ARROWS) {
    assert.equal(contentArrow(arrow, mounted, mounted), arrow);
    assert.equal(contentArrow(arrow, mounted, null), arrow);
    for (const current of Object.keys(ORIENT_DEG)) {
      const drawn = contentArrow(arrow, current, mounted);
      assert.equal(rotateArrow(drawn, ORIENT_DEG[current] - ORIENT_DEG[mounted]), arrow);
    }
  }
  assert.equal(contentArrow("left", "landscape_flipped", "landscape"), "right");
  assert.equal(contentArrow("up", "portrait", "landscape"), "left");
});

test("text colour follows the background for contrast", () => {
  assert.equal(inkFor("#ffffff"), "#111");
  assert.equal(inkFor("#fff200"), "#111");
  assert.equal(inkFor("#0b1f3a"), "#fff");
  assert.equal(inkFor("not a colour"), "#fff");
});
