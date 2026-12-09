import { useState } from "react";
import { del, post, useApi } from "../api";
import { Modal, useAction, useToast } from "../ui";

const when = (iso?: string | null) => iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
const STATE: Record<string, string> = { active: "Working", expired: "Expired", revoked: "Stopped" };

/** Make a private link that plays this layout without signing in, and see what people said. */
export default function ShareLinks({ layoutId, canWrite, unsaved, onClose }: { layoutId: number; canWrite: boolean; unsaved: boolean; onClose: () => void }) {
  const run = useAction();
  const toast = useToast();
  const { data: links, reload } = useApi<any[]>(`/layouts/${layoutId}/preview-links`);
  const [days, setDays] = useState(7);
  const [note, setNote] = useState("");
  const [fresh, setFresh] = useState<string | null>(null);

  const make = () => run(() => post(`/layouts/${layoutId}/preview-links`, { days, note: note || null })).then((r: any) => {
    if (!r) return;
    setFresh(`${location.origin}${r.path}`); setNote(""); reload();
  });
  const copy = async (url: string) => {
    try { await navigator.clipboard.writeText(url); toast("Link copied"); } catch { toast("Select the link and copy it", "error"); }
  };

  return (
    <Modal title="Share a preview" onClose={onClose} footer={<button className="btn" onClick={onClose}>Done</button>}>
      <p className="muted" style={{ marginTop: 0 }}>Anyone with the link can watch this layout play, without signing in, and tell you whether it looks good. Links stop working after the time you choose, and you can stop one sooner.</p>
      {unsaved && <p className="banner warn">The link shows the last saved version. Your latest changes are still saving.</p>}
      {canWrite && <div className="share-make">
        <label className="field"><span>Who it's for (optional)</span><input className="input" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} placeholder="For example, Sam at head office" /></label>
        <label className="field"><span>Works for</span>
          <select className="input" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Works for">
            {[1, 3, 7, 14, 30].map((d) => <option key={d} value={d}>{d === 1 ? "1 day" : `${d} days`}</option>)}
          </select></label>
        <button className="btn primary" onClick={make}>Make a link</button>
      </div>}
      {fresh && <div className="share-fresh">
        <b>Here's the link.</b> Copy it now: for safety it can't be shown again.
        <div className="row" style={{ gap: 6, marginTop: 6 }}>
          <input className="input" readOnly value={fresh} aria-label="Preview link" onFocus={(e) => e.target.select()} />
          <button className="btn" onClick={() => copy(fresh)}>Copy</button>
        </div>
      </div>}
      {links && links.length > 0 && <>
        <h3 className="share-h">Links and feedback</h3>
        <ul className="share-list">
          {links.map((l) => (
            <li key={l.id}>
              <div className="row" style={{ justifyContent: "space-between", gap: 8 }}>
                <span><b>{l.note || "Preview link"}</b> <span className={`badge ${l.state === "active" ? "ok" : ""}`}>{STATE[l.state]}</span></span>
                {l.state === "active" && canWrite && <button className="btn small ghost danger-text" onClick={() => run(() => del(`/preview-links/${l.id}`), "Link stopped").then(reload)}>Stop link</button>}
              </div>
              <div className="muted small">Made by {l.created_by || "someone"} {when(l.created_at)}. {l.state === "active" ? `Works until ${when(l.expires_at)}.` : ""} {l.views ? `Opened ${l.views} ${l.views === 1 ? "time" : "times"}, last ${when(l.last_viewed_at)}.` : "Not opened yet."}</div>
              {l.feedback.map((f: any, i: number) => (
                <div key={i} className={`share-fb ${f.verdict}`}>
                  <b>{f.name}</b> {f.verdict === "approve" ? "says it looks good" : "asked for changes"} <span className="muted small">{when(f.at)}</span>
                  {f.comment && <div>{f.comment}</div>}
                </div>
              ))}
            </li>
          ))}
        </ul>
      </>}
    </Modal>
  );
}
