import { useState } from "react";
import { del, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

export default function Campaigns() {
  const { can } = useAuth();
  const run = useAction();
  const { data, reload } = useApi<any[]>("/campaigns");
  const { data: schedules } = useApi<any[]>("/schedules");
  const [edit, setEdit] = useState<any>(null);
  const [delq, setDelq] = useState<any>(null);
  const write = can("content.write");
  return (
    <>
      <PageHead title="Campaigns" sub="Group related schedules, such as a seasonal promotion, so you can see and manage them together. Assign schedules to a campaign in the schedule editor."
        actions={write && <button className="btn primary" onClick={() => setEdit({ name: "", color: "#4f8cff" })}>New campaign</button>} />
      {data && !data.length ? <Empty title="No campaigns">Campaigns are optional. Create one to track a promotion across many schedules.</Empty> :
        <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Campaign</th><th>Runs</th><th>Schedules</th><th /></tr></thead><tbody>
          {data?.map((c) => <tr key={c.id}><td><span className="swatch" style={{ background: c.color }} /> <b>{c.name}</b><div className="muted">{c.description}</div></td>
            <td className="muted">{c.start_date || "Any time"}{c.end_date ? ` to ${c.end_date}` : ""}</td>
            <td>{c.schedule_ids.map((id: number) => schedules?.find((s) => s.id === id)?.name).filter(Boolean).join(", ") || <span className="muted">None yet</span>}</td>
            <td>{write && <><button className="btn small ghost" onClick={() => setEdit(c)}>Edit</button><button className="btn small ghost" onClick={() => setDelq(c)}>Delete</button></>}</td></tr>)}
        </tbody></table></div>}
      {edit && <Modal title={edit.id ? "Edit campaign" : "New campaign"} onClose={() => setEdit(null)} footer={<><button className="btn" onClick={() => setEdit(null)}>Cancel</button>
        <button className="btn primary" disabled={!edit.name} onClick={() => run(() => { const b = { name: edit.name, description: edit.description || null, start_date: edit.start_date || null, end_date: edit.end_date || null, color: edit.color }; return edit.id ? put(`/campaigns/${edit.id}`, b) : post("/campaigns", b); }, "Campaign saved").then((r) => { if (r) { setEdit(null); reload(); } })}>Save campaign</button></>}>
        <Field label="Name"><input className="input" autoFocus value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
        <Field label="Description"><textarea className="input" value={edit.description || ""} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
        <div className="row"><Field label="Starts"><input className="input" type="date" value={edit.start_date || ""} onChange={(e) => setEdit({ ...edit, start_date: e.target.value })} /></Field>
          <Field label="Ends"><input className="input" type="date" value={edit.end_date || ""} onChange={(e) => setEdit({ ...edit, end_date: e.target.value })} /></Field>
          <Field label="Colour"><input className="input" type="color" value={edit.color} onChange={(e) => setEdit({ ...edit, color: e.target.value })} style={{ height: 38, padding: 2 }} /></Field></div>
      </Modal>}
      {delq && <Confirm text={`Delete ${delq.name}? Its schedules are kept.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`/campaigns/${delq.id}`), "Campaign deleted").then(reload)} />}
    </>
  );
}
