import { useState } from "react";
import { del, post, useApi } from "../api";
import { Confirm, Empty, PageHead, useAction } from "../ui";

type Item = { kind: "media" | "layout" | "playlist"; id: number; name: string; thumbnail: string | null;
  deleted_at: string; deleted_by: string | null; removed_at: string };
type Data = { keep_days: number; items: Item[]; can_restore: Record<string, boolean>; can_purge: boolean };

const KIND: Record<Item["kind"], string> = { media: "Media", layout: "Layout", playlist: "Playlist" };

function daysLeft(iso: string) {
  const d = Math.ceil((new Date(iso).getTime() - Date.now()) / 86400000);
  return d <= 1 ? "Removed tomorrow" : `Removed in ${d} days`;
}
const when = (iso: string) => new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export default function Trash() {
  const run = useAction();
  const { data, reload } = useApi<Data>("/trash");
  const [forever, setForever] = useState<Item | null>(null);
  const [emptyAll, setEmptyAll] = useState(false);
  const items = data?.items || [];
  const actions = data?.can_purge && items.length > 0 &&
    <button className="btn danger" onClick={() => setEmptyAll(true)}>Delete everything here</button>;
  return (
    <>
      <PageHead title="Recently deleted" actions={actions}
        sub={`Deleted media, layouts and playlists stay here for ${data?.keep_days ?? 30} days. Restore one and it goes back to every playlist and schedule that used it.`} />
      {data && !items.length && <Empty title="Nothing here">When you delete media, a layout or a playlist, you can get it back from this page for {data.keep_days} days.</Empty>}
      {items.length > 0 && <section className="panel">
        <ul className="trash-list">
          {items.map((it) => (
            <li key={`${it.kind}-${it.id}`}>
              <div className="trash-thumb" aria-hidden>{it.thumbnail ? <img src={it.thumbnail} alt="" /> : <span>{KIND[it.kind][0]}</span>}</div>
              <div className="trash-main">
                <b>{it.name}</b>
                <div className="muted small">{KIND[it.kind]}, deleted {when(it.deleted_at)}{it.deleted_by ? ` by ${it.deleted_by}` : ""}. {daysLeft(it.removed_at)}.</div>
              </div>
              <div className="trash-actions">
                {data?.can_restore[it.kind] && <button className="btn" onClick={() => run(() => post(`/trash/${it.kind}/${it.id}/restore`), `${it.name} restored`).then(reload)}>Restore</button>}
                {data?.can_purge && <button className="btn ghost danger-text" onClick={() => setForever(it)}>Delete forever</button>}
              </div>
            </li>
          ))}
        </ul>
      </section>}
      {forever && <Confirm yes="Delete forever" text={<>Delete <b>{forever.name}</b> for good? This can't be undone, and any schedules or playlist entries that use it are removed too.</>}
        onClose={() => setForever(null)} onYes={() => run(() => del(`/trash/${forever.kind}/${forever.id}`), `${forever.name} deleted for good`).then(reload)} />}
      {emptyAll && <Confirm yes="Delete everything" text={<>Delete all {items.length} items for good? This can't be undone.</>}
        onClose={() => setEmptyAll(false)} onYes={() => run(() => del("/trash"), "Recently deleted emptied").then(reload)} />}
    </>
  );
}
