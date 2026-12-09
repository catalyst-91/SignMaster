import { test } from "node:test";
import assert from "node:assert/strict";
import { formatDuration, googleSlidesUrl, menuSections, splitDuration } from "../src/widgets-extra";

test("durations format for countdowns and count-ups", () => {
  const ms = ((2 * 24 + 3) * 3600 + 4 * 60 + 5) * 1000;
  assert.deepEqual(splitDuration(ms), { d: 2, h: 3, m: 4, s: 5 });
  assert.equal(formatDuration(ms, "clock"), "2d 03:04:05");
  assert.equal(formatDuration(ms, "days"), "2");
  assert.equal(formatDuration(ms, "words"), "2 days, 3 hours, 4 minutes");
  assert.match(formatDuration(ms, "boxes"), /<b>2<\/b><span>days<\/span>.*<b>03<\/b>/);
  assert.equal(formatDuration(-5, "clock"), "00:00:00");
});

test("Google Slides links become autoplaying embeds", () => {
  const u = googleSlidesUrl("https://docs.google.com/presentation/d/1AbC-dEf_123/edit#slide=id.p", 8)!;
  assert.equal(u, "https://docs.google.com/presentation/d/1AbC-dEf_123/embed?start=true&loop=true&delayms=8000&rm=minimal");
  assert.match(googleSlidesUrl("https://docs.google.com/presentation/d/e/2PACX-xyz/pub?start=false")!, /\/d\/e\/2PACX-xyz\/embed\?/);
  assert.equal(googleSlidesUrl("https://example.com"), null);
});

test("menu rows from a spreadsheet group into sections", () => {
  const secs = menuSections({}, { rows: [
    { Section: "Coffee", Item: "Flat white", Price: "4.5", Available: "yes" },
    { Section: "Coffee", Item: "Long black", Price: "4", Available: "sold out" },
    { Section: "Food", Item: "Toastie", Price: "9", Tags: "V" },
  ] });
  assert.deepEqual(secs.map((s) => s.title), ["Coffee", "Food"]);
  assert.equal(secs[0].items[1].available, false);
  assert.equal(secs[1].items[0].tags, "V");
  assert.deepEqual(menuSections({ sections: [{ title: "A", items: [] }] }, null), [{ title: "A", items: [] }]);
});

test("till prices and sold-out update a designed menu, matched by SKU or name", () => {
  const till = { rows: [
    { section: "Coffee", item: "Flat white", price: "5.20", available: true, sku: "FW" },
    { section: "Coffee", item: "Latte (Large)", price: "5.60", available: false, sku: "" },
    { section: "Kitchen", item: "Big Breakfast", price: "24.00", available: true, sku: "BB-1" },
  ] };
  const p = { price_sync: "match", sections: [{ title: "Hot drinks", items: [
    { name: "Flat White", price: "4.90" },
    { name: "Large latte", pos: "Latte (Large)", price: "5.50" },
    { name: "Chai", price: "5.00" },
  ] }, { title: "Brekkie", items: [{ name: "The big one", pos: "bb-1", price: "22" }] }] };
  const secs = menuSections(p, till);
  assert.deepEqual(secs.map((s) => s.title), ["Hot drinks", "Brekkie"]);
  assert.equal(secs[0].items[0].price, "5.20");
  assert.equal(secs[0].items[1].available, false);
  assert.equal(secs[0].items[2].price, "5.00"); // not on the till: unchanged
  assert.equal(secs[1].items[0].price, "24.00");
  // the whole menu straight from the till
  const whole = menuSections({}, till);
  assert.deepEqual(whole.map((s) => s.title), ["Coffee", "Kitchen"]);
  assert.equal(whole[0].items[1].available, false);
});
