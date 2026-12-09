import { useEffect, useRef, useState } from "react";

type Phase = "idle" | "connecting" | "sharing" | "ended";

const canShare = () => !!(navigator.mediaDevices && "getDisplayMedia" in navigator.mediaDevices);

/** Public page a visitor opens to show their laptop screen on a screen that staff have opened for sharing. No sign-in. */
export default function CastGuest() {
  const params = new URLSearchParams(location.search);
  const [code, setCode] = useState(params.get("code") || "");
  const [name, setName] = useState(() => localStorage.getItem("sm-cast-name") || "");
  const [phase, setPhase] = useState<Phase>("idle");
  const [msg, setMsg] = useState<string | null>(null);
  const [screen, setScreen] = useState("");
  const st = useRef<{ sid: string; token: string; pc: RTCPeerConnection | null; stream: MediaStream | null; stop: boolean }>(
    { sid: "", token: "", pc: null, stream: null, stop: false });

  useEffect(() => { document.title = "Share your screen"; return () => { void finish(true); }; }, []);

  const signal = (m: any) => fetch(`/api/v1/cast/s/${st.current.sid}/signal`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token: st.current.token, msg: m }),
  }).catch(() => undefined);

  const finish = async (sendBye: boolean, text?: string) => {
    const s = st.current;
    if (s.stop) return;
    s.stop = true;
    if (sendBye && s.sid) await signal({ type: "bye" });
    s.stream?.getTracks().forEach((t) => t.stop());
    s.pc?.close();
    s.pc = null; s.stream = null;
    if (text !== undefined) { setMsg(text); setPhase(text ? "idle" : "ended"); } else setPhase("ended");
  };

  const start = async () => {
    setMsg(null);
    const digits = code.replace(/\D/g, "");
    if (digits.length < 6) { setMsg("Enter the 6-digit code shown on the screen."); return; }
    if (!canShare()) { setMsg(noShareText()); return; }
    let stream: MediaStream;
    try {
      // Ask for the screen first: browsers only allow this straight after a click.
      stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 30 }, audio: true });
    } catch { setMsg("Screen sharing was cancelled. Choose a screen, window or tab to share."); return; }
    st.current = { sid: "", token: "", pc: null, stream, stop: false };
    setPhase("connecting");
    try {
      const r = await fetch("/api/v1/cast/join", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: digits, name: name.trim() }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "That didn't work. Check the code and try again.");
      localStorage.setItem("sm-cast-name", name.trim());
      st.current.sid = j.session; st.current.token = j.token;
      setScreen(j.screen);
      // Same network only: no STUN or TURN servers, so nothing leaves the building.
      const pc = new RTCPeerConnection({ iceServers: [] });
      st.current.pc = pc;
      stream.getTracks().forEach((t) => pc.addTrack(t, stream));
      stream.getVideoTracks()[0]?.addEventListener("ended", () => void finish(true));
      // Candidates go out after the offer, so the screen gets them in an order it can use.
      let offered = false;
      const held: RTCIceCandidateInit[] = [];
      pc.onicecandidate = (e) => {
        if (!e.candidate) return;
        if (offered) void signal({ type: "candidate", candidate: e.candidate.toJSON() });
        else held.push(e.candidate.toJSON());
      };
      pc.onconnectionstatechange = () => {
        console.debug(`screen sharing: connection ${pc.connectionState}`);
        if (pc.connectionState === "failed") void finish(true, "Your device couldn't reach the screen. Make sure you're on the same Wi-Fi as the screen, then try again.");
      };
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await signal({ type: "offer", sdp: pc.localDescription?.sdp });
      offered = true;
      for (const c of held.splice(0)) void signal({ type: "candidate", candidate: c });
      void poll();
    } catch (e: any) { await finish(false, e.message); }
  };

  const poll = async () => {
    let since = 0;
    const s = st.current;
    const deadline = Date.now() + 20000;
    let playing = false;
    // A candidate can arrive before the answer; it can only be used once the answer is applied.
    const early: RTCIceCandidateInit[] = [];
    while (!s.stop) {
      try {
        const r = await fetch(`/api/v1/cast/s/${s.sid}/poll?token=${encodeURIComponent(s.token)}&since=${since}`);
        const j = await r.json().catch(() => ({}));
        if (!r.ok || j.ended) { await finish(false, playing ? "" : "The screen stopped the share."); return; }
        for (const m of j.messages as any[]) {
          console.debug(`screen sharing: got ${m.type} (${m.seq})`);
          since = Math.max(since, m.seq);
          if (m.type === "answer" && s.pc) {
            await s.pc.setRemoteDescription({ type: "answer", sdp: m.sdp });
            for (const c of early.splice(0)) await s.pc.addIceCandidate(c).catch(() => undefined);
          } else if (m.type === "candidate" && s.pc) {
            if (s.pc.remoteDescription) await s.pc.addIceCandidate(m.candidate).catch(() => undefined);
            else early.push(m.candidate);
          }
          else if (m.type === "playing") { playing = true; setPhase("sharing"); }
          else if (m.type === "error") { await finish(true, m.message || "The screen couldn't show your screen."); return; }
          else if (m.type === "bye") { await finish(false, ""); return; }
        }
      } catch { /* network blip: keep trying */ }
      if (!playing && Date.now() > deadline) {
        await finish(true, "The screen didn't answer. Make sure you're on the same Wi-Fi as the screen, then try again.");
        return;
      }
      await new Promise((ok) => setTimeout(ok, playing ? 1500 : 500));
    }
  };

  return (
    <div className="cg-page">
      <main className="cg-card">
        {phase === "sharing" ? (
          <>
            <div className="cg-live" aria-live="polite"><span className="cg-dot" />Showing on {screen}</div>
            <p className="cg-sub">Everyone in the room can see what you share. Your screen goes straight to the display over this Wi-Fi.</p>
            <button className="cg-btn cg-stop" onClick={() => void finish(true)}>Stop sharing</button>
          </>
        ) : phase === "ended" ? (
          <>
            <h1>Sharing stopped</h1>
            <p className="cg-sub">Your screen is no longer showing{screen ? ` on ${screen}` : ""}.</p>
            <button className="cg-btn" onClick={() => { setPhase("idle"); setMsg(null); }}>Share again</button>
          </>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); void start(); }}>
            <h1>Share your screen</h1>
            <p className="cg-sub">Show your laptop on a screen here. Use the code shown in the corner of the screen.</p>
            <label className="cg-field">Code
              <input inputMode="numeric" autoComplete="off" value={code} maxLength={7} placeholder="123 456"
                onChange={(e) => setCode(e.target.value)} disabled={phase === "connecting"} />
            </label>
            <label className="cg-field">Your name <span className="cg-opt">optional, so staff know who's sharing</span>
              <input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} disabled={phase === "connecting"} />
            </label>
            {msg && <p className="cg-msg" role="alert">{msg}</p>}
            <button className="cg-btn" type="submit" disabled={phase === "connecting"}>
              {phase === "connecting" ? "Connecting…" : "Share my screen"}
            </button>
            <p className="cg-foot">Works in Chrome, Edge, Firefox and Safari on a laptop. On an iPhone or iPad, use Screen Mirroring instead if staff have turned on AirPlay for this screen.</p>
          </form>
        )}
      </main>
    </div>
  );
}

function noShareText() {
  if (!window.isSecureContext) return "Screen sharing needs a secure (https) address. Ask staff for the https link to this page.";
  if (/iPhone|iPad|Android/i.test(navigator.userAgent)) return "Phones and tablets can't share from a web page. On an iPhone or iPad, use Screen Mirroring if staff have turned on AirPlay for this screen; otherwise use a laptop.";
  return "This browser can't share its screen. Try Chrome, Edge, Firefox or Safari on a laptop.";
}
