// Standalone room door / wayfinding page: /venue/display/<token>
// For web browsers and web zones in other signage systems. URL parameters (all optional):
//   rotate=0|90|180|270   turn the page for a screen mounted on its side or upside down
//   scale=0.8..1.5        text and logo size
//   safe=T,R,B,L          margin per edge in percent, for TVs that crop the picture
//   mounted=landscape|portrait|landscape_flipped|portrait_flipped   how the screen is mounted
// The same settings can be changed on the screen: press S, or tap the top-left corner five times.
// They are kept in this browser. The last data is kept too, so the page keeps showing bookings
// through short network drops.
import { VENUE_CSS, VenueView, type VenueData } from "./venue";

const ORIENT: Record<string, string> = { "0": "landscape", "90": "portrait", "180": "landscape_flipped", "270": "portrait_flipped" };
const base = location.pathname.replace(/\/+$/, "");
const storeKey = "sm-venue:" + base.split("/").pop();
const q = new URLSearchParams(location.search);

interface Local { rotate: string; scale: number; safe: number[] }
function load(): Local {
  let saved: Partial<Local> = {};
  try { saved = JSON.parse(localStorage.getItem(storeKey + ":opts") || "{}"); } catch { /* private mode */ }
  const safe = (q.get("safe") || "").split(",").map(Number).filter((n) => !isNaN(n));
  return {
    rotate: q.get("rotate") || saved.rotate || "0",
    scale: Math.min(1.5, Math.max(0.8, Number(q.get("scale") || saved.scale || 1))),
    safe: safe.length === 4 ? safe : saved.safe || [0, 0, 0, 0],
  };
}
let local = load();

const st = document.createElement("style");
st.textContent = VENUE_CSS + `html,body{margin:0;height:100%;background:#000;overflow:hidden;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
#vn-host{position:absolute;left:0;top:0;transform-origin:0 0}
#vn-panel{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);background:#fff;color:#111;padding:20px;border-radius:12px;z-index:999;font-size:16px;min-width:280px;box-shadow:0 8px 40px rgba(0,0,0,.4)}
#vn-panel label{display:block;margin:10px 0 4px}#vn-panel input,#vn-panel select{font-size:16px;width:100%;box-sizing:border-box}
#vn-panel button{margin-top:14px;font-size:16px;padding:8px 16px}`;
document.head.appendChild(st);
const host = document.createElement("div");
host.id = "vn-host";
document.body.appendChild(host);
const media: Record<string, string> = {};
const view = new VenueView(host, (id) => (media[String(id)] ? { url: media[String(id)], video: false } : null));

function layout() {
  const W = window.innerWidth, H = window.innerHeight, r = Number(local.rotate) || 0;
  const swap = r === 90 || r === 270;
  host.style.width = (swap ? H : W) + "px";
  host.style.height = (swap ? W : H) + "px";
  const tx = r === 90 ? W : r === 180 ? W : 0, ty = r === 180 ? H : r === 270 ? H : 0;
  host.style.transform = `translate(${tx}px,${ty}px) rotate(${r}deg)`;
  const [t, rr, b, l] = local.safe;
  view.setOptions({ orientation: ORIENT[local.rotate] || "landscape", textScale: local.scale, safe: { top: t, right: rr, bottom: b, left: l } });
}

function apply(d: VenueData & { media?: Record<string, string> }) {
  for (const k of Object.keys(d.media || {})) media[k] = base + "/" + d.media![k];
  const mounted = q.get("mounted");
  view.set({ ...d, mounted: mounted || d.mounted || null });
}

async function refresh() {
  try {
    const r = await fetch(base + "/data.json", { cache: "no-store" });
    if (r.status === 404) { view.set({ error: "This display link has been turned off.", rooms: {}, entries: [], backgrounds: {}, settings: {} as any }); return; }
    if (!r.ok) throw new Error(String(r.status));
    const d = await r.json();
    try { localStorage.setItem(storeKey, JSON.stringify(d)); } catch { /* full or private */ }
    apply(d);
  } catch {
    if (!view.data) {
      try { const saved = localStorage.getItem(storeKey); if (saved) apply(JSON.parse(saved)); } catch { /* ignore */ }
    }
  }
}

function panel() {
  if (document.getElementById("vn-panel")) return;
  const p = document.createElement("div");
  p.id = "vn-panel";
  p.innerHTML = `<b>Screen settings</b>
<label>Rotation<select id="vp-rot"><option value="0">Landscape</option><option value="90">Portrait (90°)</option><option value="180">Landscape upside down (180°)</option><option value="270">Portrait (270°)</option></select></label>
<label>Text size <span id="vp-sv"></span><input id="vp-scale" type="range" min="0.8" max="1.5" step="0.05"></label>
<label>Edge margin % (top, right, bottom, left)<input id="vp-safe" placeholder="0,0,0,0"></label>
<button id="vp-done">Done</button>`;
  document.body.appendChild(p);
  const rot = p.querySelector("#vp-rot") as HTMLSelectElement, sc = p.querySelector("#vp-scale") as HTMLInputElement;
  const sf = p.querySelector("#vp-safe") as HTMLInputElement, sv = p.querySelector("#vp-sv") as HTMLElement;
  rot.value = local.rotate; sc.value = String(local.scale); sf.value = local.safe.join(","); sv.textContent = Math.round(local.scale * 100) + "%";
  const save = () => {
    const safe = sf.value.split(",").map(Number);
    local = { rotate: rot.value, scale: Number(sc.value), safe: safe.length === 4 && safe.every((n) => !isNaN(n) && n >= 0 && n <= 20) ? safe : local.safe };
    sv.textContent = Math.round(local.scale * 100) + "%";
    try { localStorage.setItem(storeKey + ":opts", JSON.stringify(local)); } catch { /* ignore */ }
    layout();
  };
  rot.onchange = save; sc.oninput = save; sf.onchange = save;
  (p.querySelector("#vp-done") as HTMLElement).onclick = () => p.remove();
}

let taps = 0, tapTimer: any = 0;
document.addEventListener("keydown", (e) => { if (e.key === "s" || e.key === "S") panel(); });
document.addEventListener("click", (e) => {
  if (e.clientX > 80 || e.clientY > 80) return;
  taps++; clearTimeout(tapTimer); tapTimer = setTimeout(() => (taps = 0), 2000);
  if (taps >= 5) { taps = 0; panel(); }
});
window.addEventListener("resize", layout);
layout();
refresh();
setInterval(refresh, 30000);
setInterval(() => view.tick(Date.now()), 500);
