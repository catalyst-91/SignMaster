import { useEffect, useState } from "react";
import { put } from "../api";
import { useFeatures } from "../features";
import { useAction } from "../ui";

/** Settings > Advanced: optional features, all off until an admin turns them on. */
export function AdvancedSettings({ canEdit }: { canEdit: boolean }) {
  const { list: loaded, reload } = useFeatures();
  const run = useAction();
  const [list, setList] = useState(loaded);
  useEffect(() => setList(loaded), [loaded]);
  const groups = Array.from(new Set(list.map((f) => f.group)));
  const toggle = (name: string, enabled: boolean, title: string) => {
    setList((l) => l.map((f) => (f.name === name ? { ...f, enabled, on_for_everyone: enabled } : f)));  // show the change at once
    return run(() => put(`/system/features/${name}`, { enabled }), enabled ? `${title} turned on` : `${title} turned off. Its data is kept.`).then(reload);
  };
  return (
    <section className="panel adv">
      <div className="panel-head"><h2>Advanced</h2></div>
      <p className="muted" style={{ marginTop: 0 }}>Optional features for particular kinds of venue. Each one is off until you turn it on. Turning one off hides it and stops it playing, but keeps its data.</p>
      {groups.map((g) => (
        <div key={g} className="adv-group">
          <h3>{g}</h3>
          {list.filter((f) => f.group === g).map((f) => (
            <label key={f.name} className="adv-row">
              <input type="checkbox" role="switch" checked={f.on_for_everyone ?? f.enabled} disabled={!canEdit} onChange={(e) => toggle(f.name, e.target.checked, f.title)} aria-describedby={`adv-${f.name}`} />
              <span><b>{f.title}</b><span id={`adv-${f.name}`} className="muted small">{f.description}{f.hidden_for_you ? " It's turned off for your own account." : ""}</span></span>
            </label>
          ))}
        </div>
      ))}
    </section>
  );
}
