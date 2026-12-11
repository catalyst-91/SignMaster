// Shared scene kit for the SIGNMASTER training films. Every function paints from u (beats) alone.
import * as M from './motion.js';
import BOX from './boxes.js';

export { M, BOX };
const { W, H, FORMAT, E, prog, lerp, clamp, springU, springKeys, SPRING, font, rrect } = M;

export const C = {
  ink: '#111317', panel: '#171a20', panel2: '#1e222a', rule: '#262a33', ruleStrong: '#343a45',
  text: '#e6e8ec', muted: '#959cab', accent: '#2ec4a9', accentInk: '#04201b', fault: '#f0616d',
};
export const DISPLAY = 'Display', MONO = 'UI';
export const P = FORMAT.portrait;
export const S = FORMAT.safe;

// ------------------------------------------------------------------ text
export function wrap(ctx, str, f, maxW) {
  ctx.font = f;
  const out = [];
  for (const para of String(str).split('\n')) {
    let line = '';
    for (const w of para.split(' ')) {
      const t = line ? line + ' ' + w : w;
      if (ctx.measureText(t).width > maxW && line) { out.push(line); line = w; } else line = t;
    }
    out.push(line);
  }
  return out;
}
// Lines rise into place one after another from u0 (masked, so they slide up from their own baseline).
export function riseLines(ctx, lines, x, y, size, lh, f, color, u, u0, stagger = 0.12, align = 'left') {
  lines.forEach((ln, i) => {
    const k = springU(u, u0 + i * stagger, SPRING.gentle);
    if (k <= 0.001) return;
    const base = y + i * lh;
    ctx.save();
    ctx.beginPath(); ctx.rect(x - 2000, base - size * 1.1, 6000, size * 1.45); ctx.clip();
    ctx.globalAlpha = clamp(k * 1.4);
    ctx.font = f; ctx.fillStyle = color; ctx.textAlign = align;
    ctx.fillText(ln, x, base + (1 - k) * size * 1.2);
    ctx.restore();
  });
  return y + lines.length * lh;
}

// ------------------------------------------------------------------ layout
// Landscape: text column on the left, screen card on the right. Portrait: card on top, text below.
export const L = P
  ? { tx: S.x, tw: S.w, ty: 1230, card: { x: S.x, y: S.y - 30, w: S.w, h: 900 } }
  : { tx: S.x, tw: 560, ty: 300, card: { x: 720, y: (H - 702) / 2, w: 1104, h: 702 } };

// Step text: "Step n of N" (mono, accent), title (display), caption (muted).
export function stepText(ctx, u, u0, { step, title, body }) {
  const tSize = P ? 62 : 60, bSize = P ? 40 : 36;
  let y = L.ty;
  if (step) {
    const k = springU(u, u0, SPRING.snappy);
    ctx.save(); ctx.globalAlpha = clamp(k * 1.5);
    ctx.font = font(P ? 30 : 28, 700, MONO); ctx.fillStyle = C.accent;
    ctx.fillText(step, L.tx + (1 - k) * -30, y);
    ctx.restore();
    y += P ? 78 : 76;
  }
  const tl = wrap(ctx, title, font(tSize, 700, DISPLAY), L.tw);
  y = riseLines(ctx, tl, L.tx, y, tSize, tSize * 1.12, font(tSize, 700, DISPLAY), C.text, u, u0 + 0.15) + (P ? 18 : 22);
  if (body) {
    const bl = wrap(ctx, body, font(bSize, 400, DISPLAY), L.tw);
    riseLines(ctx, bl, L.tx, y + bSize * 0.3, bSize, bSize * 1.38, font(bSize, 400, DISPLAY), C.muted, u, u0 + 0.45, 0.1);
  }
}

// ------------------------------------------------------------------ screenshot camera
// A view [cx, cy, vw]: centre (fractions of the image) and view width as a fraction of image width.
export function focus(img, box, card = L.card, pad = 0.35) {
  const IW = img.width, IH = img.height, ca = card.w / card.h;
  const [x, y, w, h] = box;
  let Vw = Math.max(w * IW * (1 + pad), h * IH * (1 + pad) * ca);
  Vw = Math.max(Vw, IW * 0.3);
  Vw = Math.min(Vw, IW, IH * ca);
  return [x + w / 2, y + h / 2, Vw / IW];
}
export const FULL = [0.5, 0.5, 1];
function clampView(img, [cx, cy, vw], card) {
  const IW = img.width, IH = img.height, ca = card.w / card.h;
  vw = Math.min(vw, 1, (IH * ca) / IW);
  const vh = (vw * IW) / ca / IH;
  return [clamp(cx, vw / 2, 1 - vw / 2), clamp(cy, vh / 2, 1 - vh / 2), vw];
}
// keys: [[u, view], ...]; zoom eased in log space so it reads as a constant-rate dolly.
export function viewAt(img, u, keys, card = L.card) {
  const lk = keys.map(([k, v]) => [k, [v[0], v[1], Math.log(v[2])]]);
  const [cx, cy, lv] = springKeys(u, lk, SPRING.gentle);
  return clampView(img, [cx, cy, Math.exp(lv)], card);
}
// Draws the card and returns a mapper from image fractions to canvas pixels.
export function screenCard(ctx, img, view, card = L.card, { radius = 18, lift = 1 } = {}) {
  const IW = img.width, IH = img.height;
  const [cx, cy, vw] = view;
  const s = card.w / (vw * IW);
  const ox = card.x + card.w / 2 - cx * IW * s, oy = card.y + card.h / 2 - cy * IH * s;
  ctx.save();
  ctx.globalAlpha = lift;
  rrect(ctx, card.x - 2, card.y - 2, card.w + 4, card.h + 4, radius + 2); ctx.fillStyle = C.ruleStrong; ctx.fill();
  rrect(ctx, card.x, card.y, card.w, card.h, radius); ctx.save(); ctx.clip();
  ctx.fillStyle = C.ink; ctx.fillRect(card.x, card.y, card.w, card.h);
  ctx.drawImage(img, ox, oy, IW * s, IH * s);
  ctx.restore();
  ctx.restore();
  return (b) => [ox + b[0] * IW * s, oy + b[1] * IH * s, b[2] * IW * s, b[3] * IH * s];
}
// Highlight a region: dim the rest of the card and draw an accent outline on. k in 0..1.
export function spot(ctx, map, box, k, card = L.card, { pad = 10, dim = 0.5, label } = {}) {
  if (k <= 0.001) return;
  let [x, y, w, h] = map(box);
  x -= pad; y -= pad; w += pad * 2; h += pad * 2;
  ctx.save();
  rrect(ctx, card.x, card.y, card.w, card.h, 18); ctx.clip();
  ctx.beginPath(); ctx.rect(card.x, card.y, card.w, card.h); ctx.roundRect(x, y, w, h, 12);
  ctx.fillStyle = `rgba(5,6,8,${dim * k})`; ctx.fill('evenodd');
  const per = 2 * (w + h);
  ctx.setLineDash([per * E.outCubic(k), per]);
  ctx.lineWidth = 5; ctx.strokeStyle = C.accent;
  rrect(ctx, x, y, w, h, 12); ctx.stroke();
  ctx.restore();
  if (label && k > 0.6) {
    const a = clamp((k - 0.6) / 0.4);
    ctx.save(); ctx.globalAlpha = a;
    ctx.font = font(28, 700, MONO);
    const tw = ctx.measureText(label).width + 28;
    const lx = clamp(x, card.x + 8, card.x + card.w - tw - 8), ly = y - 54 >= card.y + 6 ? y - 54 : y + h + 12;
    rrect(ctx, lx, ly, tw, 44, 8); ctx.fillStyle = C.accent; ctx.fill();
    ctx.fillStyle = C.accentInk; ctx.fillText(label, lx + 14, ly + 31);
    ctx.restore();
  }
}

// ------------------------------------------------------------------ scenes and transitions
// scenes: [{ a, b, draw(ctx, u) }]. The incoming scene slides in over the 0.75 beat before a,
// pushing the outgoing one off: both are on screen, and the first frame on beat a is the new shot.
export const WHIP = 0.75;
export function run(ctx, u, scenes) {
  M.fill(ctx, C.ink);
  for (let i = 0; i < scenes.length; i++) {
    const sc = scenes[i], next = scenes[i + 1];
    const inStart = sc.a - (i === 0 ? 0 : WHIP);
    const outEnd = next ? next.a : sc.b + 1;
    if (u < inStart || u >= outEnd) continue;
    let dx = 0;
    if (i > 0 && u < sc.a) dx = W * (1 - E.inOutCubic(prog(u, inStart, sc.a)));
    if (next && u >= next.a - WHIP) dx = -W * E.inOutCubic(prog(u, next.a - WHIP, next.a));
    ctx.save(); ctx.translate(dx, 0); sc.draw(ctx, u); ctx.restore();
  }
}
export function transitionHits(scenes) {
  const h = [];
  scenes.forEach((sc, i) => {
    if (i === 0) return;
    h.push([sc.a - 0.35, `whip into ${i}`, 'whoosh', { len: 0.45, from: 500, to: 2200, gain: 0.16 }]);
    h.push([sc.a, `land ${i}`, 'click', { gain: 0.18 }]);
  });
  return h;
}

// A screenshot step: text + card with camera keys and timed spotlights.
// opts: { img, step, title, body, keys:[[du, view]], spots:[[du0, du1, box, label]] } (du relative to a)
export function shotScene(a, b, IMGref, o) {
  return {
    a, b, draw(ctx, u) {
      const img = IMGref()[P && o.mimg ? o.mimg : o.img];
      if (!img) return;
      stepText(ctx, u, a - 0.6, o);
      // o.screen: a 16:9 picture of a screen gets a 16:9 card in portrait instead of being cropped square.
      const card = P && o.screen ? { x: L.card.x, w: L.card.w, h: Math.round(L.card.w * 9 / 16), y: L.card.y + (L.card.h - Math.round(L.card.w * 9 / 16)) / 2 } : L.card;
      const follow = P && o.follow ? [[0, (im) => focus(im, o.spots[0][2], card, 0.9)], ...o.spots.map(([d0, , bx]) => [d0 - 0.5, (im) => focus(im, bx, card, 0.9)])] : null;
      const keys = (follow || (P && o.mkeys ? o.mkeys : o.keys || [[0, FULL]])).map(([du, v]) => [a + du, typeof v === 'function' ? v(img) : v]);
      const view = viewAt(img, u, keys, card);
      const map = screenCard(ctx, img, view, card);
      for (const [d0, d1, box, label] of (P && o.mimg ? o.mspots || [] : o.spots || [])) {
        const k = E.outCubic(prog(u, a + d0, a + d0 + 0.8)) * (1 - E.inCubic(prog(u, a + d1 - 0.5, a + d1)));
        spot(ctx, map, box, k, card, { label });
      }
    },
  };
}

// Big title card: words rise per word, accent rule draws under them.
export function titleScene(a0, b, { kicker, title, sub }) {
  const a = a0 - 0.5;
  return {
    a: a0, b, draw(ctx, u) {
      const size = P ? 104 : 120;
      const f = font(size, 700, DISPLAY);
      const maxW = P ? S.w : 1500;
      const lines = wrap(ctx, title, f, maxW);
      const lh = size * 1.06;
      const total = lines.length * lh;
      const x = S.x + (P ? 0 : 40);
      let y = P ? S.y + 420 : (H - total) / 2 + size * 0.75;
      if (kicker) {
        const k = springU(u, a, SPRING.snappy);
        ctx.save(); ctx.globalAlpha = clamp(k * 1.4);
        ctx.font = font(P ? 34 : 32, 700, MONO); ctx.fillStyle = C.accent; ctx.fillText(kicker, x, y - size - 30);
        ctx.restore();
      }
      riseLines(ctx, lines, x, y, size, lh, f, C.text, u, a + 0.1, 0.22);
      const rk = E.outCubic(prog(u, a + 0.6, a + 1.8));
      ctx.fillStyle = C.accent;
      ctx.fillRect(x, y + total - lh + size * 0.42, (P ? 260 : 340) * rk, 10);
      if (sub) {
        const sf = font(P ? 42 : 40, 400, DISPLAY);
        riseLines(ctx, wrap(ctx, sub, sf, maxW), x, y + total - lh + size * 0.42 + 96, P ? 42 : 40, (P ? 42 : 40) * 1.4, sf, C.muted, u, a + 1, 0.12);
      }
    },
  };
}

// End card: tracked wordmark and a next line.
export function endScene(a, b, { next, line }) {
  return {
    a, b, draw(ctx, u) {
      const size = P ? 118 : 150;
      const f = font(size, 700, DISPLAY);
      const word = 'SIGNMASTER';
      const track = size * 0.16;
      const L2 = M.layout(ctx, word, f, track);
      const x0 = (W - L2.width) / 2, base = P ? H * 0.42 : H * 0.48;
      L2.glyphs.forEach((g, j) => {
        const k = springU(u, a + j * 0.05, SPRING.bouncy);
        if (k <= 0) return;
        ctx.save(); ctx.beginPath(); ctx.rect(0, base - size, W, size * 1.25); ctx.clip();
        M.glyph(ctx, g.ch, x0 + g.cx, base + (1 - k) * size, f, C.text);
        ctx.restore();
      });
      const rk = E.outCubic(prog(u, a + 0.8, a + 1.6));
      ctx.fillStyle = C.accent; ctx.fillRect(W / 2 - 160 * rk, base + 44, 320 * rk, 8);
      const lines = [line, next].filter(Boolean);
      lines.forEach((ln, i) => {
        const sf = font(P ? 40 : 42, i === 0 ? 400 : 700, i === 1 ? MONO : DISPLAY);
        const wl = wrap(ctx, ln, sf, P ? S.w : 1400);
        riseLines(ctx, wl, W / 2, base + 140 + i * 90 + (i ? (wrap(ctx, lines[0], font(P ? 40 : 42, 400, DISPLAY), P ? S.w : 1400).length - 1) * 56 : 0), 42, 56, sf, i === 1 ? C.accent : C.muted, u, a + 1.1 + i * 0.4, 0.1, 'center');
      });
    },
  };
}

// ------------------------------------------------------------------ diagram parts
export function node(ctx, x, y, w, h, title, sub, k = 1, { accent = false } = {}) {
  if (k <= 0.001) return;
  ctx.save();
  const s = 0.85 + 0.15 * k;
  ctx.translate(x + w / 2, y + h / 2); ctx.scale(s, s); ctx.translate(-(x + w / 2), -(y + h / 2));
  ctx.globalAlpha = clamp(k * 1.3);
  rrect(ctx, x, y, w, h, 16); ctx.fillStyle = accent ? '#0f2a26' : C.panel; ctx.fill();
  ctx.lineWidth = 3; ctx.strokeStyle = accent ? C.accent : C.ruleStrong; ctx.stroke();
  ctx.textAlign = 'center'; ctx.fillStyle = C.text;
  ctx.font = font(P ? 36 : 34, 700, DISPLAY);
  ctx.fillText(title, x + w / 2, y + h / 2 + (sub ? -4 : 12));
  if (sub) { ctx.font = font(P ? 26 : 24, 400, MONO); ctx.fillStyle = C.muted; ctx.fillText(sub, x + w / 2, y + h / 2 + 36); }
  ctx.restore();
}
// A connection drawn on (p), with packets travelling along it after it's drawn.
export function link(ctx, x1, y1, x2, y2, p, u, { broken = 0, color = C.accent, packets = true, label } = {}) {
  if (p <= 0.001) return;
  const dx = x2 - x1, dy = y2 - y1, len = Math.hypot(dx, dy);
  ctx.save();
  ctx.lineWidth = 4; ctx.lineCap = 'round';
  ctx.strokeStyle = broken > 0 ? M.mix(color, C.fault, broken) : color;
  if (broken > 0) ctx.setLineDash([14, 14 + 20 * broken]);
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x1 + dx * p, y1 + dy * p); ctx.stroke();
  ctx.setLineDash([]);
  if (packets && p >= 1 && broken < 0.5) {
    for (let i = 0; i < 3; i++) {
      const f = (((u * 0.5 + i / 3) % 1) + 1) % 1;
      ctx.beginPath(); ctx.arc(x1 + dx * f, y1 + dy * f, 7, 0, M.TAU); ctx.fillStyle = C.text; ctx.fill();
    }
  }
  if (broken > 0.5) {
    const mx = x1 + dx / 2, my = y1 + dy / 2, r = 22 * clamp((broken - 0.5) * 2);
    ctx.strokeStyle = C.fault; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.moveTo(mx - r, my - r); ctx.lineTo(mx + r, my + r); ctx.moveTo(mx + r, my - r); ctx.lineTo(mx - r, my + r); ctx.stroke();
  }
  if (label && p >= 1) {
    ctx.font = font(P ? 26 : 24, 700, MONO); ctx.fillStyle = C.muted; ctx.textAlign = 'center';
    const ang = Math.atan2(dy, dx);
    ctx.translate(x1 + dx / 2, y1 + dy / 2);
    ctx.rotate(Math.abs(ang) > Math.PI / 2 ? ang + Math.PI : ang);
    ctx.fillText(label, 0, -18);
  }
  ctx.restore();
}

// Terminal panel; lines typed on in turn. lines: [[du, text, kind]] kind: 'cmd' | 'out' | 'note'
export function terminal(ctx, u, a, box, lines, { title = 'Terminal on the server' } = {}) {
  const { x, y, w, h } = box;
  rrect(ctx, x, y, w, h, 16); ctx.fillStyle = '#0a0b0e'; ctx.fill();
  ctx.lineWidth = 2; ctx.strokeStyle = C.ruleStrong; ctx.stroke();
  ctx.fillStyle = C.panel2; rrect(ctx, x, y, w, 60, 16); ctx.fill(); ctx.fillRect(x, y + 40, w, 20);
  ctx.font = font(24, 400, MONO); ctx.fillStyle = C.muted; ctx.fillText(title, x + 28, y + 39);
  const size = P ? 30 : 34, lh = size * 1.55;
  let row = 0;
  ctx.save(); ctx.beginPath(); ctx.rect(x, y + 60, w, h - 60); ctx.clip();
  for (const [du, str, kind = 'cmd'] of lines) {
    const t0 = a + du;
    const cmd = kind === 'cmd';
    const full = (cmd ? '$ ' : kind === 'note' ? '# ' : '') + str;
    const wrapW = w - 56;
    const wl = wrap(ctx, full, font(size, cmd ? 700 : 400, MONO), wrapW);
    const nChars = cmd ? Math.floor(clamp((u - t0) / Math.max(0.6, full.length * 0.035)) * full.length) : (u >= t0 ? full.length : 0);
    if (u < t0) { row += wl.length; continue; }
    let used = 0;
    wl.forEach((ln) => {
      const show = ln.slice(0, Math.max(0, nChars - used));
      used += ln.length + 1;
      const yy = y + 60 + 46 + row * lh;
      ctx.font = font(size, cmd ? 700 : 400, MONO);
      ctx.fillStyle = kind === 'note' ? C.muted : cmd ? C.text : C.accent;
      if (cmd && show.startsWith('$ ')) { ctx.fillStyle = C.accent; ctx.fillText('$', x + 28, yy); ctx.fillStyle = C.text; ctx.fillText(show.slice(1), x + 28 + ctx.measureText('$').width, yy); }
      else ctx.fillText(show, x + 28, yy);
      if (cmd && nChars < full.length && show.length && used >= nChars) {
        const cx = x + 28 + ctx.measureText(show).width + 4;
        ctx.fillStyle = C.accent; ctx.fillRect(cx, yy - size * 0.8, size * 0.55, size);
      }
      row++;
    });
  }
  ctx.restore();
}

// Checklist / table rows ticking in. rows: [[du, text, state]] state: 'ok' | 'no' | 'dot'
export function rows(ctx, u, a, x, y, w, items, { size = P ? 42 : 44, gap = P ? 104 : 100, box = null } = {}) {
  if (box) y = box.y + (box.h - items.length * gap + 16) / 2;
  items.forEach(([du, str, state = 'ok', note], i) => {
    const k = springU(u, a + du, SPRING.snappy);
    if (k <= 0.001) return;
    const yy = y + i * gap;
    ctx.save(); ctx.globalAlpha = clamp(k * 1.3); ctx.translate((1 - k) * 60, 0);
    rrect(ctx, x, yy, w, gap - 16, 12); ctx.fillStyle = C.panel; ctx.fill();
    const cx = x + 44, cy = yy + (gap - 16) / 2;
    ctx.beginPath(); ctx.arc(cx, cy, 20, 0, M.TAU);
    ctx.fillStyle = state === 'no' ? C.fault : state === 'dot' ? C.ruleStrong : C.accent; ctx.fill();
    ctx.strokeStyle = state === 'no' ? '#2a0d10' : C.accentInk; ctx.lineWidth = 5; ctx.lineCap = 'round';
    ctx.beginPath();
    if (state === 'ok') { ctx.moveTo(cx - 9, cy + 1); ctx.lineTo(cx - 2, cy + 8); ctx.lineTo(cx + 10, cy - 7); }
    else if (state === 'no') { ctx.moveTo(cx - 7, cy - 7); ctx.lineTo(cx + 7, cy + 7); ctx.moveTo(cx + 7, cy - 7); ctx.lineTo(cx - 7, cy + 7); }
    ctx.stroke();
    ctx.font = font(size, 400, DISPLAY); ctx.fillStyle = C.text;
    ctx.fillText(str, x + 88, cy + size * 0.35);
    if (note) { ctx.font = font(size * 0.7, 700, MONO); ctx.fillStyle = state === 'no' ? C.fault : C.accent; ctx.textAlign = 'right'; ctx.fillText(note, x + w - 28, cy + size * 0.25); }
    ctx.restore();
  });
}

// Pills that spring in, wrapping across lines.
export function chips(ctx, u, a, x, y, w, labels, { size = 44, stagger = 0.25 } = {}) {
  let cx = x, cy = y;
  const h = size * 1.9, gap = 18;
  labels.forEach((lab, i) => {
    ctx.font = font(size, 700, DISPLAY);
    const tw = ctx.measureText(lab).width + size * 1.4;
    if (cx + tw > x + w) { cx = x; cy += h + gap; }
    const k = springU(u, a + i * stagger, SPRING.bouncy);
    if (k > 0.001) {
      ctx.save();
      ctx.translate(cx + tw / 2, cy + h / 2); ctx.scale(k, k); ctx.translate(-(cx + tw / 2), -(cy + h / 2));
      rrect(ctx, cx, cy, tw, h, h / 2); ctx.fillStyle = C.panel2; ctx.fill();
      ctx.lineWidth = 3; ctx.strokeStyle = C.accent; ctx.stroke();
      ctx.fillStyle = C.text; ctx.fillText(lab, cx + size * 0.7, cy + h / 2 + size * 0.36);
      ctx.restore();
    }
    cx += tw + gap;
  });
}

// Text-only step: step text plus a custom panel painter in the card area.
export function panelScene(a, b, o, paint) {
  return { a, b, draw(ctx, u) { stepText(ctx, u, a - 0.6, o); paint(ctx, u, L.card); } };
}

export const FONTS = [font(60, 700, DISPLAY), font(40, 400, DISPLAY), font(28, 700, MONO), font(28, 400, MONO)];
export const SAMPLES = 6;

// A phone screenshot in a phone-shaped frame, with optional spotlights. In landscape the phone sits at
// the left of the card and a magnified lens of o.zoom (image fractions) springs in beside it.
// opts: { img, step, title, body, zoom:[x,y,w,h], spots:[[du0, du1, box, label]] } (du relative to a)
export function phoneScene(a, b, IMGref, o) {
  return {
    a, b, draw(ctx, u) {
      const img = IMGref()[o.img];
      if (!img) return;
      stepText(ctx, u, a - 0.6, o);
      const c = L.card, ph = c.h, pw = Math.round(ph * 0.5);
      const lens = !P && o.zoom;
      const k = springU(u, a - 0.5, SPRING.gentle);
      const x = lens ? c.x + 16 : c.x + (c.w - pw) / 2, y = c.y + (1 - k) * 90;
      const s = pw / img.width;
      ctx.save();
      ctx.globalAlpha = clamp(k * 1.5);
      rrect(ctx, x - 16, y - 16, pw + 32, ph + 32, 52); ctx.fillStyle = '#05060a'; ctx.fill();
      ctx.lineWidth = 3; ctx.strokeStyle = C.ruleStrong; ctx.stroke();
      rrect(ctx, x, y, pw, ph, 38); ctx.save(); ctx.clip();
      ctx.fillStyle = '#ffffff'; ctx.fillRect(x, y, pw, ph);
      ctx.drawImage(img, x, y, img.width * s, img.height * s);
      ctx.restore();
      ctx.restore();
      const map = (bx) => [x + bx[0] * img.width * s, y + bx[1] * img.height * s, bx[2] * img.width * s, bx[3] * img.height * s];
      const card = { x, y, w: pw, h: ph };
      for (const [d0, d1, box, label] of o.spots || []) {
        const kk = E.outCubic(prog(u, a + d0, a + d0 + 0.8)) * (1 - E.inCubic(prog(u, a + d1 - 0.5, a + d1)));
        spot(ctx, map, box, kk, card, { label, pad: 8 });
      }
      if (lens) {
        const [zx, zy, zw, zh] = o.zoom;
        const lx = x + pw + 64, lw = c.x + c.w - lx, lh = Math.min(c.h, lw * (zh * img.height) / (zw * img.width));
        const lk = springU(u, a + 0.8, SPRING.snappy);
        if (lk > 0.001) {
          const ly = c.y + (c.h - lh) / 2;
          ctx.save();
          ctx.globalAlpha = clamp(lk * 1.4);
          ctx.translate(lx + (1 - lk) * -60, ly);
          rrect(ctx, -3, -3, lw + 6, lh + 6, 20); ctx.fillStyle = C.accent; ctx.fill();
          rrect(ctx, 0, 0, lw, lh, 18); ctx.save(); ctx.clip();
          ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, lw, lh);
          ctx.drawImage(img, zx * img.width, zy * img.height, zw * img.width, zh * img.height, 0, 0, lw, lh * (zh * img.height) / (zh * img.height));
          ctx.restore();
          ctx.restore();
        }
      }
    },
  };
}
