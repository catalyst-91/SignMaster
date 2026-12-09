import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { get } from "./api";

export type Page = { to: string; label: string };
type Hit = { kind: string; id: string | number; name: string; detail?: string; to: string; thumbnail?: string | null };

const KIND: Record<string, string> = { page: "Page", player: "Player", layout: "Layout", playlist: "Playlist", media: "Media",
  schedule: "Schedule", site: "Site", group: "Group" };

/** Ctrl+K / ⌘K: jump to any page, screen, layout, playlist, file, schedule or site by typing part of its name. */
export default function QuickSearch({ pages }: { pages: Page[] }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [active, setActive] = useState(0);
  const nav = useNavigate();
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setOpen((o) => !o); }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("sm-quick-search", onOpen);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener("sm-quick-search", onOpen); };
  }, []);
  useEffect(() => { if (open) { setQ(""); setHits([]); setActive(0); setTimeout(() => input.current?.focus(), 0); } }, [open]);
  useEffect(() => {
    const term = q.trim();
    if (!term) { setHits([]); return; }
    const t = setTimeout(() => get<{ results: Hit[] }>(`/search?q=${encodeURIComponent(term)}`).then((r) => setHits(r.results)).catch(() => setHits([])), 150);
    return () => clearTimeout(t);
  }, [q]);

  const results = useMemo(() => {
    const term = q.trim().toLowerCase();
    const pageHits: Hit[] = (term ? pages.filter((p) => p.label.toLowerCase().includes(term)) : pages.slice(0, 8))
      .map((p) => ({ kind: "page", id: p.to, name: p.label, to: p.to }));
    return [...pageHits, ...hits];
  }, [q, hits, pages]);
  useEffect(() => { setActive(0); }, [results.length]);

  if (!open) return null;
  const go = (h: Hit) => { setOpen(false); nav(h.to); };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") setOpen(false);
    else if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === "Enter" && results[active]) go(results[active]);
  };
  return (
    <div className="qs-backdrop" onMouseDown={() => setOpen(false)}>
      <div className="qs" role="dialog" aria-modal="true" aria-label="Quick search" onMouseDown={(e) => e.stopPropagation()}>
        <input ref={input} className="qs-input" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey}
          placeholder="Search screens, layouts, playlists, media, schedules and pages" aria-label="Search"
          role="combobox" aria-expanded="true" aria-controls="qs-list" aria-activedescendant={results[active] ? `qs-${active}` : undefined} />
        <ul id="qs-list" className="qs-list" role="listbox">
          {results.map((h, i) => (
            <li key={`${h.kind}-${h.id}`} id={`qs-${i}`} role="option" aria-selected={i === active}
              className={i === active ? "on" : ""} onMouseEnter={() => setActive(i)} onClick={() => go(h)}>
              <span className="qs-thumb" aria-hidden>{h.thumbnail ? <img src={h.thumbnail} alt="" /> : KIND[h.kind]?.[0]}</span>
              <span className="qs-name">{h.name}{h.detail ? <span className="muted small"> {h.detail}</span> : null}</span>
              <span className="qs-kind muted small">{KIND[h.kind] || h.kind}</span>
            </li>
          ))}
          {q.trim() && !results.length && <li className="qs-none muted">Nothing called “{q.trim()}”</li>}
        </ul>
        <div className="qs-foot muted small">↑ ↓ to choose, Enter to open, Esc to close</div>
      </div>
    </div>
  );
}
