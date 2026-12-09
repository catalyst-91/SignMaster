import { useState } from "react";
import { del, post, put, useApi } from "../api";
import { Confirm, Field, Modal, useAction, useToast } from "../ui";

export type QrLink = { id: number; code: string; name: string; target_url: string; active: boolean; short_url: string;
  scans: { today: number; week: number; month: number; all: number } };

/** Daily scans for the last 30 days: one series, so no legend; each bar has a hover label and the totals sit beside it. */
function ScanBars({ id }: { id: number }) {
  const { data } = useApi<{ days: { day: string; count: number }[] }>(`/qr-links/${id}/scans?days=30`);
  const [hover, setHover] = useState<number | null>(null);
  if (!data) return <div className="qr-bars" />;
  const max = Math.max(1, ...data.days.map((d) => d.count));
  const fmt = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" });
  const h = hover !== null ? data.days[hover] : null;
  return (
    <div className="qr-bars-wrap">
      <div className="qr-bars" role="img" aria-label={`Scans per day for the last 30 days, most ${max} in a day`} onMouseLeave={() => setHover(null)}>
        {data.days.map((d, i) => (
          <span key={d.day} className={`qr-bar ${hover === i ? "on" : ""}`} onMouseEnter={() => setHover(i)}>
            <i style={{ height: d.count ? `${Math.max(6, (d.count / max) * 100)}%` : 0 }} />
          </span>
        ))}
      </div>
      <div className="qr-bars-axis muted small"><span>{fmt(data.days[0].day)}</span><span>{h ? `${fmt(h.day)}: ${h.count} ${h.count === 1 ? "scan" : "scans"}` : "Last 30 days"}</span><span>Today</span></div>
    </div>
  );
}

export default function QrLinks({ canWrite, onUse }: { canWrite: boolean; onUse: (url: string) => void }) {
  const run = useAction();
  const toast = useToast();
  const { data: links, reload } = useApi<QrLink[]>("/qr-links");
  const [edit, setEdit] = useState<Partial<QrLink> | null>(null);
  const [delq, setDelq] = useState<QrLink | null>(null);
  const save = () => run(() => edit!.id ? put(`/qr-links/${edit!.id}`, { name: edit!.name, target_url: edit!.target_url, active: edit!.active ?? true })
    : post("/qr-links", { name: edit!.name, target_url: edit!.target_url }), edit!.id ? "Saved" : "Link made").then((r: any) => {
    if (!r) return;
    setEdit(null); reload();
    if (!edit!.id) onUse(r.short_url);
  });
  const copy = async (url: string) => { try { await navigator.clipboard.writeText(url); toast("Link copied"); } catch { toast(url); } };

  return (
    <section className="panel qr-links">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", gap: 12 }}>
        <div>
          <h3 style={{ margin: 0 }}>Codes that count scans</h3>
          <p className="muted" style={{ margin: "4px 0 0" }}>The code points to a short link on this server, which counts the scan and sends the phone on to your web address. You can change the address later without reprinting. Only a number per day is kept.</p>
        </div>
        {canWrite && <button className="btn" onClick={() => setEdit({ name: "", target_url: "https://" })}>Add a link</button>}
      </div>
      {links && !links.length && <p className="muted">No links yet. Add one to see how many people scan a code on your screens or posters.</p>}
      <ul className="qr-link-list">
        {links?.map((l) => (
          <li key={l.id} className={l.active ? "" : "off"}>
            <div className="qr-link-main">
              <b>{l.name}</b>{!l.active && <span className="badge">Off</span>}
              <div className="muted small qr-link-urls"><code>{l.short_url}</code> goes to <span title={l.target_url}>{l.target_url}</span></div>
              <div className="qr-link-counts"><span><b>{l.scans.today}</b> today</span><span><b>{l.scans.week}</b> this week</span><span><b>{l.scans.month}</b> in 30 days</span><span><b>{l.scans.all}</b> in all</span></div>
            </div>
            <ScanBars id={l.id} />
            <div className="qr-link-actions">
              <button className="btn small primary" onClick={() => onUse(l.short_url)}>Make the code</button>
              <button className="btn small" onClick={() => copy(l.short_url)}>Copy link</button>
              {canWrite && <button className="btn small ghost" onClick={() => setEdit(l)}>Edit</button>}
              {canWrite && <button className="btn small ghost danger-text" onClick={() => setDelq(l)}>Delete</button>}
            </div>
          </li>
        ))}
      </ul>
      {edit && <Modal title={edit.id ? "Edit link" : "Add a link that counts scans"} onClose={() => setEdit(null)}
        footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button><button className="btn primary" disabled={!edit.name || !(edit.target_url || "").startsWith("http")} onClick={save}>{edit.id ? "Save" : "Make the link"}</button></>}>
        <Field label="Name, for you"><input className="input" value={edit.name || ""} maxLength={200} onChange={(e) => setEdit({ ...edit, name: e.target.value })} placeholder="For example, Lunch menu poster" /></Field>
        <Field label="Where it sends people"><input className="input" type="url" value={edit.target_url || ""} onChange={(e) => setEdit({ ...edit, target_url: e.target.value })} placeholder="https://example.com/menu" /></Field>
        {edit.id && <label className="check"><input type="checkbox" checked={edit.active ?? true} onChange={(e) => setEdit({ ...edit, active: e.target.checked })} /> Link is on (when off, scanning shows a "not in use" page)</label>}
      </Modal>}
      {delq && <Confirm text={<>Delete <b>{delq.name}</b> and its scan counts? Codes already printed or on screens will stop working.</>} onClose={() => setDelq(null)} onYes={() => run(() => del(`/qr-links/${delq.id}`), "Link deleted").then(reload)} />}
    </section>
  );
}
