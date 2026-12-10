/* Wraps window.SignmasterAndroid (see SignmasterBridge.kt) into window.signmasterNative. */
(function () {
  var w = window, A = w.SignmasterAndroid;
  if (!A) return;
  var pending = {}, seq = 0;
  w.__smResolve = function (id, value) { var p = pending[id]; delete pending[id]; if (p) p(value); };
  function async(method, args) {
    return new Promise(function (resolve) { var id = "c" + (++seq); pending[id] = resolve; A[method].apply(A, [id].concat(args || [])); });
  }
  function json(s) { try { return JSON.parse(s); } catch (e) { return {}; } }
  var c = w.SIGNMASTER_CONFIG || {};
  var caps = json(A.capabilities());
  w.signmasterNative = {
    platform: "android",
    deviceInfo: function () { return json(A.deviceInfo()); },
    capabilities: function () { return caps; },
    setDisplayPower: function (on) { return Promise.resolve(A.setDisplayPower(!!on)); },
    reboot: function () { return Promise.resolve(A.reboot()); },
    screenshot: function () { return async("screenshot"); },
    storage: function () { return Promise.resolve(json(A.storage())); },
    displayResolution: function () { return Promise.resolve(json(A.displayResolution())); },
    discover: function (ms) { return async("discover", [ms || 3000]); },
    setVolume: function (v) { A.setVolume(v); return Promise.resolve(); },
    setAudioOutput: function (o) { var r = A.setAudioOutput(o); return Promise.resolve(r === "false" ? false : r); },
    // Launch on boot: on unless turned off here (kept by the app, so it survives restarts and updates)
    setAutostart: A.setAutostart ? function (on) { return Promise.resolve(json(A.setAutostart(on === undefined ? "" : String(!!on)))); } : undefined,
    serverUrl: function () { return c.server || null; },
    enrollmentKey: function () { return c.enrollment_key || null; },
    updateApp: caps.updater ? function (url, sha256, version) { return async("updateApp", [url || "", sha256 || "", version || ""]); } : undefined,
  };
})();
