/* Signmaster native bridge for LG webOS Signage (SCAP). SCAP classes (Power, DeviceInfo, Storage,
 * Signage) are loaded by the platform when the app is installed as a signage app; calls that aren't
 * available report "unsupported". Not verified on hardware in this repository. */
(function () {
  var w = window;
  var c = w.SIGNMASTER_CONFIG || {};
  function scap(cls, method, opts) {
    return new Promise(function (resolve, reject) {
      try {
        var o = new w[cls]();
        o[method](function (r) { resolve(r || {}); }, function (e) { reject(e); }, opts || {});
      } catch (e) { reject(e); }
    });
  }
  w.signmasterNative = {
    platform: "webos",
    deviceInfo: function () {
      return scap("DeviceInfo", "getPlatformInfo").then(function (r) {
        return { model: r.modelName, serial: r.serialNumber, os_version: "webOS " + (r.firmwareVersion || ""), uid: r.serialNumber };
      }).catch(function () { return {}; });
    },
    capabilities: function () {
      return { native_wrapper: "webos", display_power_control: typeof w.Power === "function", reboot: typeof w.Power === "function",
        screenshot: typeof w.Signage === "function", audio_output_control: "none" };
    },
    setDisplayPower: function (on) {
      if (typeof w.Power !== "function") return Promise.resolve("unsupported");
      return scap("Power", "setDisplayMode", { displayMode: on ? "Active" : "Screen Off" }).then(function () { return "confirmed"; }, function () { return "unsupported"; });
    },
    getDisplayPower: function () {
      return scap("Power", "getPowerStatus").then(function (r) { return r.displayMode === "Screen Off" ? "standby" : "on"; }, function () { return "unknown"; });
    },
    reboot: function () { return scap("Power", "executePowerCommand", { powerCommand: "reboot" }).catch(function () { location.reload(); }); },
    screenshot: function () {
      return scap("Signage", "captureScreen", { save: false, thumbnail: false }).then(function (r) { return r.data ? "data:image/jpeg;base64," + r.data : null; }, function () { return null; });
    },
    storage: function () {
      return scap("Storage", "getStorageInfo").then(function (r) { return { total: r.total * 1024, free: r.free * 1024 }; }, function () { return {}; });
    },
    serverUrl: function () { return c.server || null; },
    enrollmentKey: function () { return c.enrollment_key || null; },
  };
})();
