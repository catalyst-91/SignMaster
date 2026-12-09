// Screen sharing (receiving side). A guest's browser sends its screen straight to this player over
// the local network with WebRTC; the server only passes the setup messages (offer, answer and
// network candidates). The picture covers the content while sharing; emergency messages stay on top.
import type { Api } from "./api";

export interface CastConfig { enabled: boolean; show_code: boolean; code: string | null; until_ms: number | null; airplay?: boolean }

type Log = (level: string, msg: string) => void;

export class CastReceiver {
  cfg: CastConfig | null = null;
  pc: RTCPeerConnection | null = null;
  session = "";
  video: HTMLVideoElement | null = null;
  layer: HTMLElement | null = null;
  badge: HTMLElement | null = null;
  pending: RTCIceCandidateInit[] = [];
  /** Candidates that arrived before their session's offer (kept for the latest session only). */
  early: { session: string; list: RTCIceCandidateInit[] } = { session: "", list: [] };
  name = "";

  private airplayOn = false;

  constructor(private api: () => Api, private log: Log, private root: () => HTMLElement,
    private airplay: (on: boolean, name: string) => void = () => undefined) {}

  /** Apply the manifest's sharing settings (null = off). */
  configure(cfg: CastConfig | null | undefined, screenName: string, now: number) {
    const on = !!cfg?.enabled && (!cfg.until_ms || cfg.until_ms > now);
    this.cfg = on ? cfg! : null;
    const air = on && cfg!.airplay !== false;
    if (air !== this.airplayOn || (air && screenName !== this.name)) { this.airplayOn = air; this.airplay(air, screenName); }
    this.name = screenName;
    if (!on && this.session) this.stop("sharing turned off");
    this.renderBadge(screenName);
  }

  /** The time limit passes even when the player is offline. */
  tick(now: number, screenName: string) {
    if (this.cfg?.until_ms && this.cfg.until_ms <= now) this.configure(null, screenName, now);
  }

  private renderBadge(screenName: string) {
    this.badge?.remove();
    this.badge = null;
    const c = this.cfg;
    if (!c || !c.show_code || !c.code || this.session) return;
    const url = `${this.api().base.replace(/\/$/, "")}/cast`;
    const el = document.createElement("div");
    el.className = "sm-cast-badge";
    const qr = document.createElement("div");
    qr.className = "sm-cast-qr";
    this.api().request(`/api/v1/device/qr.svg?data=${encodeURIComponent(`${url}?code=${c.code}`)}`)
      .then((r) => (r.ok ? r.text() : "")).then((svg) => { if (svg.startsWith("<svg")) qr.innerHTML = svg; }).catch(() => undefined);
    const txt = document.createElement("div");
    const l1 = document.createElement("div"); l1.className = "sm-cast-l1"; l1.textContent = `Share your screen to ${screenName}`;
    const l2 = document.createElement("div"); l2.textContent = `Go to ${url.replace(/^https?:\/\//, "")}`;
    const l3 = document.createElement("div"); l3.className = "sm-cast-code"; l3.textContent = `${c.code.slice(0, 3)} ${c.code.slice(3)}`;
    txt.append(l1, l2, l3);
    el.append(qr, txt);
    this.root().appendChild(el);
    this.badge = el;
  }

  private send(msg: any) {
    if (!this.session) return Promise.resolve();
    return this.api().post(`/api/v1/device/cast/${this.session}/signal`, { msg })
      .catch((e) => { console.debug(`screen sharing: sending ${msg.type} failed: ${e?.message || e}`); });
  }

  /** A setup message from the guest. */
  async signal(session: string, msg: any) {
    console.debug(`screen sharing: ${msg?.type} for ${session}${this.cfg ? "" : " ignored (sharing is off here)"}`);
    if (!this.cfg) return;
    try {
      if (msg.type === "offer") {
        if (this.session && this.session !== session) this.stop("replaced");
        this.session = session;
        if (this.early.session === session) this.pending.push(...this.early.list);
        this.early = { session: "", list: [] };
        this.renderBadge(this.name);
        await this.open(msg.sdp);
      } else if (msg.type === "candidate" && session === this.session) {
        if (this.pc?.remoteDescription) await this.pc.addIceCandidate(msg.candidate);
        else this.pending.push(msg.candidate);
      } else if (msg.type === "candidate") {
        if (this.early.session !== session) this.early = { session, list: [] };
        if (this.early.list.length < 50) this.early.list.push(msg.candidate);
      }
    } catch (e: any) {
      this.log("warn", `screen sharing failed: ${e?.message || e}`);
      console.debug(`screen sharing: failed: ${e?.message || e}`);
      this.send({ type: "error", message: "The screen couldn't start showing your screen." });
      this.stop("error");
    }
  }

  private async open(sdp: string) {
    this.pc?.close();
    // Same network only: host candidates are enough, so no STUN or TURN servers are contacted.
    const pc = new RTCPeerConnection({ iceServers: [] });
    this.pc = pc;
    // Candidates go out after the answer, so the guest never gets one before it can use it.
    let answered = false;
    const held: RTCIceCandidateInit[] = [];
    pc.onicecandidate = (e) => {
      if (!e.candidate) return;
      if (answered) this.send({ type: "candidate", candidate: e.candidate.toJSON() });
      else held.push(e.candidate.toJSON());
    };
    pc.ontrack = (e) => this.show(e.streams[0] || new MediaStream([e.track]));
    pc.onconnectionstatechange = () => {
      console.debug(`screen sharing: connection ${pc.connectionState}`);
      if (pc !== this.pc) return;
      if (pc.connectionState === "connected") this.send({ type: "playing" });
      if (pc.connectionState === "failed" || pc.connectionState === "closed") this.stop("connection " + pc.connectionState);
    };
    console.debug("screen sharing: answering");
    await pc.setRemoteDescription({ type: "offer", sdp });
    for (const c of this.pending.splice(0)) await pc.addIceCandidate(c).catch(() => undefined);
    const answer = await pc.createAnswer();
    await pc.setLocalDescription(answer);
    await this.send({ type: "answer", sdp: pc.localDescription?.sdp });
    answered = true;
    for (const c of held.splice(0)) this.send({ type: "candidate", candidate: c });
    console.debug("screen sharing: answer sent");
    this.log("info", "screen sharing: guest connecting");
  }

  private show(stream: MediaStream) {
    if (!this.layer) {
      this.layer = document.createElement("div");
      this.layer.className = "sm-cast";
      this.video = document.createElement("video");
      this.video.autoplay = true;
      this.video.playsInline = true;
      this.layer.appendChild(this.video);
      this.root().appendChild(this.layer);
    }
    this.video!.srcObject = stream;
    this.video!.play().catch(() => { this.video!.muted = true; this.video!.play().catch(() => undefined); });
    stream.getVideoTracks()[0]?.addEventListener("ended", () => this.stop("guest stopped"));
    this.log("info", "screen sharing: showing the guest's screen");
  }

  /** The guest stopped, staff turned it off, or the connection dropped. */
  stop(reason: string, session?: string) {
    if (session && session !== this.session) return;
    if (this.session) this.log("info", `screen sharing ended (${reason})`);
    this.pc?.close();
    this.pc = null;
    this.pending = [];
    this.session = "";
    if (this.video) this.video.srcObject = null;
    this.layer?.remove();
    this.layer = null;
    this.video = null;
    if (this.cfg) this.renderBadge(this.name);
  }

  get sharing() { return !!this.layer; }
}
