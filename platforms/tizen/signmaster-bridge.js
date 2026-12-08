/* Signmaster native bridge for Samsung Tizen signage (SSSP). Uses Samsung's b2bapis/webapis when the
 * app has the matching privileges; every call that isn't available reports "unsupported".
 * API names follow Samsung's B2B documentation; not verified on hardware in this repository. */
(function () {
  var w = window;
  function has(path) { try { return path.split(".").reduce(function (o, k) { return o && o[k]; }, w) != null; } catch (e) { return false; } }
  var c = w.SIGNMASTER_CONFIG || {};
  w.signmasterNative = {
    platform: "tizen",
    deviceInfo: function () {
      var info = {};
      try { info.serial = w.webapis.productinfo.getSerialNumber(); } catch (e) { /* no privilege */ }
      try { info.model = w.webapis.productinfo.getRealModel(); } catch (e) { /* older firmware */ }
      try { info.os_version = "Tizen " + w.tizen.systeminfo.getCapability("http://tizen.org/feature/platform.version"); } catch (e) { /* ignore */ }
      try { info.uid = w.webapis.productinfo.getDuid(); } catch (e) { info.uid = info.serial; }
      return info;
    },
    capabilities: function () {
      return { native_wrapper: "tizen", display_power_control: has("b2bapis.b2bcontrol.setPanelMute"),
        reboot: has("b2bapis.b2bcontrol.rebootDevice"), screenshot: has("b2bapis.b2bcontrol.captureScreen"), audio_output_control: "none" };
    },
    setDisplayPower: function (on) {
      return new Promise(function (resolve) {
        if (!has("b2bapis.b2bcontrol.setPanelMute")) return resolve("unsupported");
        try { w.b2bapis.b2bcontrol.setPanelMute(on ? "OFF" : "ON", function () { resolve("confirmed"); }, function () { resolve("unsupported"); }); }
        catch (e) { resolve("unsupported"); }
      });
    },
    getDisplayPower: function () {
      return new Promise(function (resolve) {
        try { resolve(w.b2bapis.b2bcontrol.getPanelMuteStatus() === "ON" ? "standby" : "on"); } catch (e) { resolve("unknown"); }
      });
    },
    reboot: function () {
      return new Promise(function (resolve) { try { w.b2bapis.b2bcontrol.rebootDevice(resolve, resolve); } catch (e) { location.reload(); resolve(); } });
    },
    screenshot: function () {
      return new Promise(function (resolve) {
        if (!has("b2bapis.b2bcontrol.captureScreen")) return resolve(null);
        try { w.b2bapis.b2bcontrol.captureScreen(function (path) { resolve(path && path.indexOf("data:") === 0 ? path : null); }, function () { resolve(null); }); }
        catch (e) { resolve(null); }
      });
    },
    storage: function () {
      return new Promise(function (resolve) {
        try {
          w.tizen.systeminfo.getPropertyValue("STORAGE", function (s) {
            var u = (s.units || [])[0] || {};
            resolve({ total: u.capacity, free: u.availableCapacity });
          }, function () { resolve({}); });
        } catch (e) { resolve({}); }
      });
    },
    setVolume: function (v) { try { w.tizen.tvaudiocontrol.setVolume(Math.round(v * 100)); } catch (e) { /* ignore */ } return Promise.resolve(); },
    serverUrl: function () { return c.server || null; },
    enrollmentKey: function () { return c.enrollment_key || null; },
  };
})();
