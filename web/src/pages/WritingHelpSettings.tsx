import { useState } from "react";
import { put, useApi } from "../api";
import { resetWriteHelpStatus } from "../studio/WriteHelp";
import { Field, useAction } from "../ui";

/** Admin card: turn on writing help in the Studio with an Anthropic API key. */
export function WritingHelpSettings() {
  const run = useAction();
  const { data, reload } = useApi<any>("/ai/config");
  const [key, setKey] = useState("");
  if (!data) return null;
  const save = (body: any, ok: string) => run(() => put("/ai/config", body), ok).then((r) => { if (r) { setKey(""); resetWriteHelpStatus(); reload(); } });
  return (
    <section className="panel">
      <div className="panel-head"><h2>Writing help</h2></div>
      <p className="muted" style={{ marginTop: 0 }}>Adds a Help me write button to text and tickers in the Studio. It suggests new wording, makes text shorter or friendlier, fixes spelling and translates, using Claude from Anthropic.</p>
      <p className="muted small">Only the words in the box, the request typed and other words on the same layout are sent to Anthropic. Usage is billed to your Anthropic account. Get a key from the Claude Console under API keys.</p>
      <Field label="Anthropic API key" hint={data.has_key ? `A key ending ${data.key_hint || "in ****"} is saved. Paste a new one to replace it.` : "Starts with sk-ant-. It's stored encrypted and never shown again."}>
        <input className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={data.has_key ? "********" : "sk-ant-…"} />
      </Field>
      <label className="check"><input type="checkbox" checked={data.enabled} disabled={!data.has_key && !key} onChange={(e) => save({ enabled: e.target.checked, api_key: key || undefined }, e.target.checked ? "Writing help is on" : "Writing help is off")} />Show writing help in the Studio</label>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn primary" disabled={!key.trim()} onClick={() => save({ api_key: key, enabled: true }, "Key saved and writing help turned on")}>Save key</button>
        {data.has_key && <button className="btn ghost danger-text" onClick={() => save({ clear_key: true, enabled: false }, "Key removed")}>Remove key</button>}
      </div>
    </section>
  );
}
