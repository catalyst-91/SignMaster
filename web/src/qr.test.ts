import { describe, expect, it } from "vitest";
import { qrPayload } from "./qr";

describe("qrPayload", () => {
  it("trims links and returns nothing for empty fields", () => {
    expect(qrPayload("url", { url: "  https://example.com/menu " })).toBe("https://example.com/menu");
    expect(qrPayload("url", {})).toBe("");
    expect(qrPayload("contact", { org: "No name" })).toBe("");
  });

  it("escapes Wi-Fi separators and handles open networks", () => {
    expect(qrPayload("wifi", { ssid: "Cafe;Guest", password: "a:b", security: "WPA" })).toBe("WIFI:T:WPA;S:Cafe\\;Guest;P:a\\:b;;");
    expect(qrPayload("wifi", { ssid: "Lobby", security: "nopass" })).toBe("WIFI:T:nopass;S:Lobby;;");
    expect(qrPayload("wifi", { ssid: "Hidden", password: "x", hidden: "1" })).toBe("WIFI:T:WPA;S:Hidden;P:x;H:true;;");
  });

  it("builds a vCard with only the fields given", () => {
    expect(qrPayload("contact", { name: "Sam Lee", tel: "+61 7 3000 0000" }).split("\n"))
      .toEqual(["BEGIN:VCARD", "VERSION:3.0", "FN:Sam Lee", "TEL:+61 7 3000 0000", "END:VCARD"]);
  });

  it("encodes email subject and body with %20 for spaces", () => {
    expect(qrPayload("email", { to: "hello@example.com", subject: "Book a table" })).toBe("mailto:hello@example.com?subject=Book%20a%20table");
    expect(qrPayload("email", { to: "hello@example.com" })).toBe("mailto:hello@example.com");
  });

  it("strips spaces from phone numbers", () => {
    expect(qrPayload("phone", { tel: "07 3000 0000" })).toBe("tel:0730000000");
    expect(qrPayload("sms", { tel: "0400 000 000", body: "Hi" })).toBe("SMSTO:0400000000:Hi");
  });
});
