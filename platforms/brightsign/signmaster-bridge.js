/* Signmaster native bridge for BrightSign (roHtmlWidget with nodejs_enabled). Device details come
 * from @brightsign Node modules; display power, reboot, screenshots and audio routing go to
 * autorun.brs over BSMessagePort. Not verified on hardware in this repository. */
(function () {
  var w = window;
  var req = typeof w.require === "function" ? w.require : null;
  function mod(name) { try { return req ? req(name) : null; } catch (e) { return null; } }
  var port = null;
  try { port = new w.BSMessagePort(); } catch (e) { /* not on a BrightSign */ }
  var waiting = [];
  if (port) port.onbsmessage = function (m) {
    var d = m && m.data || {};
    if (d.kind === "screenshot" && waiting.length) waiting.shift()(d.path);
  };
  function send(obj) { if (port) port.PostBSMessage(obj); return !!port; }
  var c = w.SIGNMASTER_CONFIG || {};
  var saved = null;
  try { saved = localStorage.getItem("sm-bs-audio"); } catch (e) { /* ignore */ }

  w.signmasterNative = {
    platform: "brightsign",
    deviceInfo: function () {
      var D = mod("@brightsign/deviceinfo");
      if (!D) return {};
      var d = new D();
      return { model: d.model, serial: d.serialNumber, os_version: "BrightSign OS " + d.osVersion, uid: d.serialNumber };
    },
    capabilities: function () {
      return { native_wrapper: "brightsign", display_power_control: !!port, reboot: !!port, screenshot: !!port,
        audio_output_control: port ? "native" : "none", discovery: !!mod("dgram") };
    },
    setDisplayPower: function (on) { return Promise.resolve(send({ action: "display", on: on ? "1" : "0" }) ? "confirmed" : "unsupported"); },
    reboot: function () { send({ action: "reboot" }); return Promise.resolve(); },
    screenshot: function () {
      return new Promise(function (resolve) {
        if (!send({ action: "screenshot" })) return resolve(null);
        waiting.push(function (path) {
          fetch(path).then(function (r) { return r.blob(); }).then(resolve, function () { resolve(null); });
        });
        setTimeout(function () { resolve(null); }, 15000);
      });
    },
    storage: function () {
      var S = mod("@brightsign/storageinfo");
      if (!S) return Promise.resolve({});
      return new S().getStorageInfo("/storage/sd").then(function (r) { return { total: r.fileSystemSize || r.size, free: r.bytesFree || r.free }; }, function () { return {}; });
    },
    discover: function (ms) {
      var dgram = mod("dgram");
      if (!dgram) return Promise.resolve([]);
      return new Promise(function (resolve) {
        var found = {};
        var sock = dgram.createSocket("udp4");
        sock.on("message", function (msg, r) {
          try { var d = JSON.parse(String(msg)); found[r.address] = { host: r.address, port: d.port, scheme: d.scheme || "http" }; } catch (e) { /* not ours */ }
        });
        sock.bind(function () { sock.setBroadcast(true); sock.send("SIGNMASTER_DISCOVER", 8089, "255.255.255.255"); });
        setTimeout(function () { try { sock.close(); } catch (e) { /* closed */ } resolve(Object.keys(found).map(function (k) { return found[k]; })); }, ms || 3000);
      });
    },
    setAudioOutput: function (output) {
      // The widget restarts with the new output; skip if it's already in effect.
      if (!port) return Promise.resolve(false);
      if (saved === output) return Promise.resolve(output);
      try { localStorage.setItem("sm-bs-audio", output); } catch (e) { /* ignore */ }
      send({ action: "audio", output: output });
      return Promise.resolve(output);
    },
    audioOutputs: function () { return Promise.resolve(["hdmi", "analog", "spdif", "usb"]); },
    serverUrl: function () { return c.server || null; },
    enrollmentKey: function () { return c.enrollment_key || null; },
  };
})();
