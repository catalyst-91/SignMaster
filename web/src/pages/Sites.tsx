import { useState } from "react";
import { del, fmtBytes, post, put, useApi } from "../api";
import { useAuth } from "../auth";
import { SiteOptionsModal } from "./SiteWayfinding";
import { Confirm, Empty, Field, Modal, PageHead, useAction } from "../ui";

export default function Sites() {
  const { can } = useAuth();
  const run = useAction();
  const sites = useApi<any[]>("/sites");
  const groups = useApi<any[]>("/groups");
  const syncs = useApi<any[]>("/sync-groups");
  const { data: players } = useApi<any[]>("/players");
  const [edit, setEdit] = useState<{ kind: "site" | "group" | "sync"; item: any } | null>(null);
  const [siteOpts, setSiteOpts] = useState<any | null>(null);
  const [delq, setDelq] = useState<{ kind: string; item: any } | null>(null);
  const manage = can("players.manage");
  const pname = (id: string) => players?.find((p) => p.id === id)?.name || id.slice(0, 8);
  const reloadAll = () => { sites.reload(); groups.reload(); syncs.reload(); };
  const path = (k: string) => (k === "site" ? "/sites" : k === "group" ? "/groups" : "/sync-groups");

  return (
    <>
      <PageHead title="Sites and groups" sub="Sites set the timezone for their players. Groups let one schedule reach many players. Sync groups make players change items at the same moment, for video walls." />
      <div className="grid-3">
        <section className="panel">
          <div className="panel-head"><h2>Sites</h2>{manage && <button className="btn small" onClick={() => setEdit({ kind: "site", item: { name: "", timezone: "Australia/Brisbane" } })}>Add site</button>}</div>
          {sites.data?.length ? sites.data.map((s) => (
            <div key={s.id} className="list-row"><div><b>{s.name}</b><div className="muted">{s.timezone}{s.address ? `, ${s.address}` : ""}</div>
              {s.sharing?.enabled && <div className="muted small">Sharing downloads: {s.sharing.sharing_players === 1 ? "1 player is" : `${s.sharing.sharing_players} players are`} sharing{s.sharing.peer_bytes ? `, ${fmtBytes(s.sharing.peer_bytes)} fetched locally` : ""}</div>}</div>
              <span className="muted">{(players || []).filter((p) => p.site_id === s.id).length} players</span>
              {manage && <><button className="btn small ghost" onClick={() => setSiteOpts(s)}>Directions</button><button className="btn small ghost" onClick={() => setEdit({ kind: "site", item: s })}>Edit</button><button className="btn small ghost" onClick={() => setDelq({ kind: "site", item: s })}>Delete</button></>}</div>
          )) : <Empty title="No sites">Add a site for each building or location.</Empty>}
        </section>
        <section className="panel">
          <div className="panel-head"><h2>Groups</h2>{manage && <button className="btn small" onClick={() => setEdit({ kind: "group", item: { name: "", player_ids: [] } })}>Add group</button>}</div>
          {groups.data?.length ? groups.data.map((g) => (
            <div key={g.id} className="list-row"><div><b>{g.name}</b><div className="muted">{g.player_ids.map(pname).join(", ") || "No players"}</div></div>
              {manage && <><button className="btn small ghost" onClick={() => setEdit({ kind: "group", item: g })}>Edit</button><button className="btn small ghost" onClick={() => setDelq({ kind: "group", item: g })}>Delete</button></>}</div>
          )) : <Empty title="No groups">Groups such as "Foyer screens" let you schedule many players at once.</Empty>}
        </section>
        <section className="panel">
          <div className="panel-head"><h2>Sync groups</h2>{manage && <button className="btn small" onClick={() => setEdit({ kind: "sync", item: { name: "", player_ids: [] } })}>Add sync group</button>}</div>
          {syncs.data?.length ? syncs.data.map((g) => (
            <div key={g.id} className="list-row"><div><b>{g.name}</b><div className="muted">{g.player_ids.map(pname).join(", ") || "No players"}</div></div>
              {manage && <><button className="btn small ghost" onClick={() => setEdit({ kind: "sync", item: g })}>Edit</button><button className="btn small ghost" onClick={() => setDelq({ kind: "sync", item: g })}>Delete</button></>}</div>
          )) : <Empty title="No sync groups">Give synchronised players the same playlist; they will switch items together using the server clock.</Empty>}
        </section>
      </div>
      {edit && <EditModal kind={edit.kind} item={edit.item} players={players || []} sites={sites.data || []} onClose={() => setEdit(null)}
        onSave={(body) => run(() => (edit.item.id ? put(`${path(edit.kind)}/${edit.item.id}`, body) : post(path(edit.kind), body)), "Saved").then((r) => { if (r) { setEdit(null); reloadAll(); } })} />}
      {siteOpts && <SiteOptionsModal site={siteOpts} onClose={() => setSiteOpts(null)} onSaved={reloadAll} />}
      {delq && <Confirm text={`Delete ${delq.item.name}? Players are kept.`} onClose={() => setDelq(null)} onYes={() => run(() => del(`${path(delq.kind)}/${delq.item.id}`), "Deleted").then(reloadAll)} />}
    </>
  );
}

function EditModal({ kind, item, players, sites, onClose, onSave }: { kind: string; item: any; players: any[]; sites: any[]; onClose: () => void; onSave: (b: any) => void }) {
  const [f, setF] = useState<any>({ ...item });
  const title = `${item.id ? "Edit" : "Add"} ${kind === "site" ? "site" : kind === "group" ? "group" : "sync group"}`;
  const body = kind === "site" ? { name: f.name, timezone: f.timezone, address: f.address || null, notes: f.notes || null,
    options: { ...(f.options || {}), local_sharing: !!f.options?.local_sharing } }
    : kind === "group" ? { name: f.name, site_id: f.site_id || null, description: f.description || null, player_ids: f.player_ids } : { name: f.name, player_ids: f.player_ids };
  return (
    <Modal title={title} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={!f.name} onClick={() => onSave(body)}>Save</button></>}>
      <Field label="Name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoFocus /></Field>
      {kind === "site" && <>
        <Field label="Timezone" hint="IANA name, for example Australia/Brisbane or Australia/Sydney."><input className="input" value={f.timezone} onChange={(e) => setF({ ...f, timezone: e.target.value })} list="tz-list" /></Field>
        <datalist id="tz-list">{(Intl as any).supportedValuesOf?.("timeZone").map((z: string) => <option key={z} value={z} />)}</datalist>
        <Field label="Address"><input className="input" value={f.address || ""} onChange={(e) => setF({ ...f, address: e.target.value })} /></Field>
        <label className="check"><input type="checkbox" checked={!!f.options?.local_sharing} onChange={(e) => setF({ ...f, options: { ...(f.options || {}), local_sharing: e.target.checked } })} />
          Players here share downloads with each other</label>
        <p className="muted small" style={{ margin: "-4px 0 0" }}>Windows and Linux players at this site pass new content to each other over the local network, so each file comes over the internet once. Every file is still checked, and anything a player can't get locally comes from the server.</p>
      </>}
      {kind === "group" && <Field label="Site"><select className="input" value={f.site_id ?? ""} onChange={(e) => setF({ ...f, site_id: e.target.value ? Number(e.target.value) : null })}><option value="">Any</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>}
      {kind !== "site" && <Field label="Players">
        <div className="check-list">{players.filter((p) => !p.revoked).map((p) => <label key={p.id} className="check"><input type="checkbox" checked={f.player_ids.includes(p.id)} onChange={(e) => setF({ ...f, player_ids: e.target.checked ? [...f.player_ids, p.id] : f.player_ids.filter((x: string) => x !== p.id) })} />{p.name}</label>)}</div>
      </Field>}
      {kind === "sync" && <p className="muted">A player can belong to one sync group. Adding it here moves it out of any other.</p>}
    </Modal>
  );
}
