import { useState } from "react";
import { ApiError, ago, fmtBytes, get, post, useApi } from "../api";
import { useAuth } from "../auth";
import { Field, Modal, PageHead, Tabs, useAction } from "../ui";

export default function Deployments() {
  const { can } = useAuth();
  const run = useAction();
  const { data: settings } = useApi<any>("/settings");
  const { data: recent, reload } = useApi<any[]>("/deployments?limit=100");
  const { data: rollouts, reload: reloadRollouts } = useApi<any[]>("/rollouts");
  const [tab, setTab] = useState<"recent" | "rollouts">("recent");
  const [publishing, setPublishing] = useState(false);
  const refresh = () => { reload(); reloadRollouts(); };
  return (
    <>
      <PageHead title="Deployments" sub={settings?.auto_publish ? "Automatic publishing is on: saved changes reach players straight away. Turn it off in Settings to review and stage changes here first." : "Automatic publishing is off. Changes reach players only when you publish them here."}
        actions={can("deploy.publish") && <button className="btn primary" onClick={() => setPublishing(true)}>Check and publish</button>} />
      <Tabs value={tab} onChange={setTab} tabs={[["recent", "Recent deployments"], ["rollouts", `Staged rollouts (${rollouts?.filter((r) => r.status === "testing").length || 0} testing)`]]} />
      {tab === "recent" && <div className="panel table-wrap" style={{ padding: 0 }}><table className="table"><thead><tr><th>Player</th><th>Version</th><th>Status</th><th>Note</th><th>Published</th><th>Active since</th><th /></tr></thead><tbody>
        {recent?.map((d) => <tr key={d.id}><td><b>{d.player_name}</b></td><td className="mono">{d.version.slice(0, 10)}</td><td><span className={`badge ${d.status === "active" ? "live" : d.status === "failed" ? "fault" : d.status === "published" ? "tally" : ""}`}>{d.status === "published" ? "waiting for player" : d.status}</span></td>
          <td className="muted">{d.note}</td><td className="muted">{ago(d.created_at)}</td><td className="muted">{d.activated_at ? ago(d.activated_at) : "–"}</td>
          <td>{can("deploy.publish") && d.status === "superseded" && <button className="btn small ghost" onClick={() => run(() => post("/deployments/rollback", { player_id: d.player_id, deployment_id: d.id }), `Rolled ${d.player_name} back`).then(refresh)}>Roll back to this</button>}</td></tr>)}
      </tbody></table></div>}
      {tab === "rollouts" && (rollouts?.length ? rollouts.map((r) => (
        <section key={r.id} className="panel" style={{ marginBottom: 12 }}>
          <div className="panel-head"><h2>Rollout started {ago(r.created_at)}</h2><span className={`badge ${r.status === "testing" ? "tally" : r.status === "promoted" ? "live" : ""}`}>{r.status}</span></div>
          <p className="muted" style={{ marginTop: 0 }}>Test players get the new content first. When they confirm it is playing, promote it to the other {r.remaining_player_ids.length} players.</p>
          {r.test_players.map((t: any) => <div key={t.player_id} className="list-row"><b>{t.name}</b><span className={`badge ${t.status === "active" ? "live" : t.status === "failed" ? "fault" : "tally"}`}>{t.status === "active" ? "confirmed playing" : t.status}</span></div>)}
          {r.status === "testing" && can("deploy.publish") && <div className="row" style={{ marginTop: 10 }}>
            <button className="btn primary" disabled={!r.verified} onClick={() => run(() => post(`/rollouts/${r.id}/promote`), "Promoted to all players").then(refresh)}>Promote to everyone</button>
            {!r.verified && <button className="btn" onClick={() => run(() => post(`/rollouts/${r.id}/promote?force=true`), "Promoted without confirmation").then(refresh)}>Promote without confirmation</button>}
            <button className="btn danger" onClick={() => run(() => post(`/rollouts/${r.id}/cancel`), "Rollout cancelled; test players rolled back").then(refresh)}>Cancel and roll back</button>
          </div>}
        </section>)) : <p className="muted">No staged rollouts. Choose test players when publishing to start one.</p>)}
      {publishing && <PublishModal onClose={() => { setPublishing(false); refresh(); }} />}
    </>
  );
}

function PublishModal({ onClose }: { onClose: () => void }) {
  const run = useAction();
  const { data: players } = useApi<any[]>("/players");
  const [targets, setTargets] = useState<string[]>([]);
  const [tests, setTests] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [pre, setPre] = useState<any>(null);
  const [checking, setChecking] = useState(false);
  const live = (players || []).filter((p) => !p.revoked);
  const check = async () => { setChecking(true); try { setPre(await post("/deployments/preflight", { player_ids: targets })); } finally { setChecking(false); } };
  const publish = async (ignore = false) => {
    try {
      const r: any = await post("/deployments/publish", { player_ids: targets, note: note || null, test_player_ids: tests, ignore_errors: ignore });
      run(async () => r, r.rollout_id ? `Sent to ${r.test_players.length} test players first` : `Published to ${r.published.length} players (${r.unchanged.length} already up to date)`);
      onClose();
    } catch (e) { if (e instanceof ApiError && e.detail?.players) setPre({ ok: false, players: e.detail.players }); else run(() => Promise.reject(e)); }
  };
  return (
    <Modal wide title="Check and publish" onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn" disabled={!targets.length || checking} onClick={check}>Run preflight check</button>
      <button className="btn primary" disabled={!targets.length || !pre || !pre.ok} onClick={() => publish(false)}>{tests.length ? "Start staged rollout" : "Publish"}</button>
      {pre && !pre.ok && <button className="btn danger" onClick={() => publish(true)}>Publish despite errors</button>}</>}>
      <div className="form-grid">
        <div>
          <Field label="Players"><div className="row" style={{ marginBottom: 6 }}><button className="btn small ghost" onClick={() => { setTargets(live.map((p) => p.id)); setPre(null); }}>All</button><button className="btn small ghost" onClick={() => { setTargets([]); setPre(null); }}>None</button></div>
            <div className="check-list">{live.map((p) => <label key={p.id} className="check"><input type="checkbox" checked={targets.includes(p.id)} onChange={(e) => { setPre(null); setTargets(e.target.checked ? [...targets, p.id] : targets.filter((x) => x !== p.id)); }} />{p.name}</label>)}</div></Field>
          <Field label="Test first on (optional)" hint="Staged rollout: only these get the change until you promote it."><div className="check-list">{live.filter((p) => targets.includes(p.id)).map((p) => <label key={p.id} className="check"><input type="checkbox" checked={tests.includes(p.id)} onChange={(e) => setTests(e.target.checked ? [...tests, p.id] : tests.filter((x) => x !== p.id))} />{p.name}{p.is_test_player ? " (test player)" : ""}</label>)}</div></Field>
          <Field label="Note"><input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder="December menu update" /></Field>
        </div>
        <div>
          <h3 style={{ marginTop: 0 }}>Preflight</h3>
          {!pre && <p className="muted">Checks each player's storage, codecs, resolution limits, orientation, missing media and schedule conflicts before anything is sent.</p>}
          {pre?.players.map((r: any) => <div key={r.player_id} className="preflight-row"><div className="row"><span className={`badge ${r.ok ? "live" : "fault"}`}>{r.ok ? "ready" : "blocked"}</span><b>{r.player_name}</b><span className="muted">{fmtBytes(r.total_bytes)}{r.changed ? "" : ", no changes"}</span></div>
            {r.issues.map((i: any, k: number) => <div key={k} className={`issue ${i.level}`}>{i.message}</div>)}</div>)}
        </div>
      </div>
    </Modal>
  );
}
void get;
