"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { EventEmitter } = require("node:events");
const { findUxplay, uxplayArgs, AirPlayReceiver } = require("../airplay");

function fakeSpawn() {
  const calls = [];
  const fn = (bin, args) => { const c = new EventEmitter(); c.killed = false; c.kill = () => { c.killed = true; c.emit("exit", null); }; calls.push({ bin, args, c }); return c; };
  fn.calls = calls;
  return fn;
}

test("AirPlay is only offered on Linux when UxPlay is installed", () => {
  assert.equal(findUxplay("win32"), null);
  assert.equal(findUxplay("linux", () => ({ status: 1, stdout: "" })), null);
  assert.equal(findUxplay("linux", () => ({ status: 0, stdout: "/usr/bin/uxplay\n" })), "/usr/bin/uxplay");
  assert.deepEqual(uxplayArgs("Lobby <1>"), ["-n", "Lobby 1", "-nh", "-fs"]);
  assert.deepEqual(uxplayArgs(""), ["-n", "Signmaster screen", "-nh", "-fs"]);
});

test("AirPlay receiver starts once, restarts on a new name and stops when turned off", () => {
  const spawn = fakeSpawn();
  const r = new AirPlayReceiver({ bin: "/usr/bin/uxplay", spawn });
  assert.equal(r.set(true, "Lobby"), true);
  assert.equal(r.set(true, "Lobby"), true);
  assert.equal(spawn.calls.length, 1);
  r.set(true, "Reception");
  assert.equal(spawn.calls.length, 2);
  assert.equal(spawn.calls[0].c.killed, true);
  assert.equal(spawn.calls[1].args[1], "Reception");
  assert.equal(r.set(false, "Reception"), false);
  assert.equal(spawn.calls[1].c.killed, true);
  assert.equal(r.child, null);
  assert.equal(new AirPlayReceiver({ bin: null, spawn }).set(true, "x"), false);
});
