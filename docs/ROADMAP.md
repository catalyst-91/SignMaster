# Roadmap

Work still to do, most important first.

## Next

1. **Test on real hardware**: Samsung Tizen, LG webOS, BrightSign, an Android signage box, a
   Philips Android display, Raspberry Pi 4/5, and Windows mini PCs. Record results in
   [COMPATIBILITY.md](COMPATIBILITY.md).
2. **First tagged release** so CI builds every installer, and fix whatever the first CI runs find.
3. **Code signing** for the Windows installers and a release-signed Android APK.
4. **Run the Windows installer and Ubuntu script on clean machines.**

## Soon

- Touch actions on BrightSign (touch overlay events).
- HDMI-CEC display control from Windows players with a USB-CEC adapter.
- Choosing the HDMI or jack output on Android where the device's API allows it.
- Hosting signed Tizen widgets on the Signmaster server for URL Launcher installs.
- Dashboard tests beyond the QR tool, including end-to-end tests of the Studio.

## Later

- macOS player.
- Single sign-on (SAML or OpenID Connect) for the dashboard.
- Multi-tenant hosting for managed service providers.
- **Variable message signs.** The groundwork is in place (sign profiles, NTCIP 1203 MULTI,
  a driver interface and a preview API; off by default). Next: an NTCIP 1203 driver, a sign table
  and dashboard pages, scheduling and emergency messages to signs. See [VMS.md](VMS.md).
- Audience analytics from camera sensors (opt-in, on-device only).
