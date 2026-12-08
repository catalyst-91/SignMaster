import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Field, PageHead, useAction } from "../ui";

type Kind = "url" | "wifi" | "contact" | "email" | "phone" | "sms" | "text";
const KINDS: [Kind, string][] = [["url", "Link"], ["wifi", "Wi-Fi"], ["contact", "Contact"], ["email", "Email"], ["phone", "Phone"], ["sms", "SMS"], ["text", "Text"]];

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

export default function QrTool() {
  const { can } = useAuth();
  const run = useAction();
  const [kind, setKind] = useState<Kind>("url");
  const [f, setF] = useState<Record<string, string>>({ url: "https://", security: "WPA" });
  const [dark, setDark] = useState("#000000");
  const [light, setLight] = useState("#ffffff");
  const [ecc, setEcc] = useState("m");
  const [svg, setSvg] = useState("");
  const [err, setErr] = useState("");
  const data = useMemo(() => qrPayload(kind, f), [kind, f]);
  const qs = (fmt: string, extra: Record<string, string> = {}) => new URLSearchParams({ data, fmt, dark, light, error: ecc, ...extra }).toString();
  useEffect(() => {
    if (!data) { setSvg(""); return; }
    const h = setTimeout(() => fetch(`/api/v1/tools/qr?${qs("svg", { scale: "8" })}`, { credentials: "same-origin" })
      .then(async (r) => { if (!r.ok) throw new Error((await r.json()).detail || "Could not make a QR code"); return r.text(); })
      .then((t) => { setSvg(t); setErr(""); }).catch((e) => { setSvg(""); setErr(e.message); }), 200);
    return () => clearTimeout(h);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, dark, light, ecc]);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const inp = (k: string, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) =>
    <Field label={label}><input className="input" value={f[k] || ""} onChange={set(k)} {...props} /></Field>;
  const saveToLibrary = async () => {
    const blob = await (await fetch(`/api/v1/tools/qr?${qs("png", { scale: "20" })}`, { credentials: "same-origin" })).blob();
    const fd = new FormData();
    fd.append("file", new File([blob], `QR ${KINDS.find(([k]) => k === kind)![1]}.png`, { type: "image/png" }));
    await run(() => api("/media", { form: fd, method: "POST" }), "Saved to the media library");
  };
  const contrastLow = useMemo(() => {
    const lum = (h: string) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
    const [a, b] = [lum(dark), lum(light)];
    return a >= b || (b + 0.05) / (a + 0.05) < 4;
  }, [dark, light]);
  return (
    <>
      <PageHead title="QR codes" sub="Make a QR code for a link, Wi-Fi network, contact card or message. Download it, or save it to the media library to use in layouts and playlists. In the Studio, the QR code element makes one directly on the screen." />
      <div className="grid2 qr-grid">
        <section className="panel">
          <div className="seg-ctl full" role="tablist" aria-label="QR code type">{KINDS.map(([k, l]) => <button key={k} role="tab" aria-selected={kind === k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{l}</button>)}</div>
          {kind === "url" && inp("url", "Web address", { type: "url", placeholder: "https://example.com" })}
          {kind === "wifi" && <>
            {inp("ssid", "Network name")}
            <Field label="Security"><select className="input" value={f.security || "WPA"} onChange={set("security")}><option value="WPA">WPA or WPA2</option><option value="WEP">WEP</option><option value="nopass">None</option></select></Field>
            {f.security !== "nopass" && inp("password", "Password")}
            <label className="check"><input type="checkbox" checked={f.hidden === "1"} onChange={(e) => setF({ ...f, hidden: e.target.checked ? "1" : "" })} /> Hidden network</label>
          </>}
          {kind === "contact" && <>{inp("name", "Name")}{inp("org", "Organisation")}{inp("title", "Job title")}{inp("tel", "Phone", { type: "tel" })}{inp("email", "Email", { type: "email" })}{inp("web", "Website")}</>}
          {kind === "email" && <>{inp("to", "Send to", { type: "email" })}{inp("subject", "Subject")}<Field label="Message"><textarea className="input" rows={3} value={f.body || ""} onChange={set("body")} /></Field></>}
          {kind === "phone" && inp("tel", "Phone number", { type: "tel" })}
          {kind === "sms" && <>{inp("tel", "Phone number", { type: "tel" })}<Field label="Message"><textarea className="input" rows={3} value={f.body || ""} onChange={set("body")} /></Field></>}
          {kind === "text" && <Field label="Text"><textarea className="input" rows={4} value={f.text || ""} onChange={set("text")} /></Field>}
          <h4 className="qr-sub">Appearance</h4>
          <div className="row" style={{ gap: 16, alignItems: "flex-end" }}>
            <Field label="Code colour"><input type="color" className="input color" value={dark} onChange={(e) => setDark(e.target.value)} /></Field>
            <Field label="Background"><input type="color" className="input color" value={light} onChange={(e) => setLight(e.target.value)} /></Field>
            <Field label="Damage tolerance"><select className="input" value={ecc} onChange={(e) => setEcc(e.target.value)}>
              <option value="l">Low (7%)</option><option value="m">Medium (15%)</option><option value="q">High (25%)</option><option value="h">Highest (30%)</option></select></Field>
          </div>
          <p className="muted" style={{ fontSize: 13, margin: "4px 0 0" }}>Higher damage tolerance survives scratches and stickers but makes a denser code.</p>
          {contrastLow && <div className="banner tally">Phones read dark codes on light backgrounds best. These colours may not scan.</div>}
        </section>
        <section className="panel qr-preview-panel">
          <div className="qr-preview" style={{ background: light }}>{svg ? <div dangerouslySetInnerHTML={{ __html: svg }} /> : <span className="muted">{err || "Fill in the details to see the code."}</span>}</div>
          {data && <p className="muted qr-data" title={data}>Encodes: <code>{data.length > 90 ? data.slice(0, 90) + "…" : data}</code></p>}
          <div className="row" style={{ gap: 8, justifyContent: "center" }}>
            <a className={`btn ${svg ? "" : "disabled"}`} aria-disabled={!svg} href={svg ? `/api/v1/tools/qr?${qs("png", { scale: "20", download: "true" })}` : undefined}>Download PNG</a>
            <a className={`btn ${svg ? "" : "disabled"}`} aria-disabled={!svg} href={svg ? `/api/v1/tools/qr?${qs("svg", { scale: "10", download: "true" })}` : undefined}>Download SVG</a>
            {can("content.write") && <button className="btn primary" disabled={!svg} onClick={saveToLibrary}>Save to media library</button>}
          </div>
          <p className="muted qr-tip">Print or display it at least 2 cm wide for every 20 cm of scanning distance. Test it with a phone before you publish.</p>
        </section>
      </div>
    </>
  );
}
