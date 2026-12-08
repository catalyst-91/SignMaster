/** Builds the text encoded in a QR code for each kind of code the QR tool offers. */
export type Kind = "url" | "wifi" | "contact" | "email" | "phone" | "sms" | "text";
export const KINDS: [Kind, string][] = [["url", "Link"], ["wifi", "Wi-Fi"], ["contact", "Contact"], ["email", "Email"], ["phone", "Phone"], ["sms", "SMS"], ["text", "Text"]];

/** Escapes the characters Wi-Fi and MECARD payloads treat as separators. */
const esc = (v: string) => v.replace(/([\;,:"])/g, "\\$1");

export function qrPayload(kind: Kind, f: Record<string, string>): string {
  switch (kind) {
    case "url": return f.url?.trim() || "";
    case "wifi": return f.ssid ? `WIFI:T:${f.security || "WPA"};S:${esc(f.ssid)};${f.security === "nopass" ? "" : `P:${esc(f.password || "")};`}${f.hidden === "1" ? "H:true;" : ""};` : "";
    case "contact": {
      if (!f.name) return "";
      const lines = ["BEGIN:VCARD", "VERSION:3.0", `FN:${f.name}`];
      if (f.org) lines.push(`ORG:${f.org}`);
      if (f.title) lines.push(`TITLE:${f.title}`);
      if (f.tel) lines.push(`TEL:${f.tel}`);
      if (f.email) lines.push(`EMAIL:${f.email}`);
      if (f.web) lines.push(`URL:${f.web}`);
      lines.push("END:VCARD");
      return lines.join("\n");
    }
    case "email": return f.to ? `mailto:${f.to}${f.subject || f.body ? `?${new URLSearchParams({ ...(f.subject ? { subject: f.subject } : {}), ...(f.body ? { body: f.body } : {}) }).toString().replace(/\+/g, "%20")}` : ""}` : "";
    case "phone": return f.tel ? `tel:${f.tel.replace(/\s+/g, "")}` : "";
    case "sms": return f.tel ? `SMSTO:${f.tel.replace(/\s+/g, "")}:${f.body || ""}` : "";
    default: return f.text || "";
  }
}
