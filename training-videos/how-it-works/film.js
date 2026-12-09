// How SIGNMASTER works (60 s, 96 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, BOX, C, DISPLAY, MONO, P, S, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, node, link, focus, FULL, screenCard, wrap, riseLines, FONTS, SAMPLES } from '../shared/kit.js';

const { W, H, E, prog, springU, SPRING, font, clamp } = M;
let IMG = {};
const I = () => IMG;

// Hook: the real café screen fills the frame, dimmed, title on the left.
const hook = {
  a: 0, b: 8, draw(ctx, u) {
    const img = IMG.menu; if (!img) return;
    const z = 1.04 * (1.16 / 1.04) ** E.inOutSine(prog(u, 0, 8));
    M.cover(ctx, img, 0, 0, W, H, { fx: P ? 0.2 : 0.5, fy: 0.5, zoom: z });
    ctx.fillStyle = 'rgba(10,11,14,0.84)'; ctx.fillRect(0, 0, W, H);
    const size = P ? 120 : 132, f = font(size, 700, DISPLAY);
    const lines = P ? ['One dashboard.', 'Every screen,', 'everywhere.'] : ['One dashboard.', 'Every screen, everywhere.'];
    const x = S.x + (P ? 0 : 40), y0 = P ? 820 : 470;
    riseLines(ctx, lines, x, y0, size, size * 1.08, f, C.text, u, -0.2, 0.5);
    const rk = E.outCubic(prog(u, 1.4, 2.6));
    ctx.fillStyle = C.accent; ctx.fillRect(x, y0 + (lines.length - 1) * size * 1.08 + 48, 340 * rk, 10);
    const sf = font(P ? 44 : 42, 400, DISPLAY);
    riseLines(ctx, wrap(ctx, 'A quick tour of how SIGNMASTER runs your screens.', sf, P ? S.w : 1300), x, y0 + (lines.length - 1) * size * 1.08 + 140, 44, 60, sf, C.muted, u, 2.2);
  },
};

// The big picture: cloud server and three sites.
const picture = panelScene(8, 20, { step: 'The big picture', title: 'Your server runs in the cloud', body: 'Screens at any site connect to it over a normal internet connection.' }, (ctx, u, c) => {
  const a = 8;
  const sw = P ? 420 : 440, sh = 140;
  const sx = c.x + (c.w - sw) / 2, sy = c.y + 30;
  node(ctx, sx, sy, sw, sh, 'SIGNMASTER server', 'in the cloud', springU(u, a - 0.6, SPRING.bouncy), { accent: true });
  const names = [['Lobby', 'Brisbane'], ['Café', 'Gold Coast'], ['Warehouse', 'Toowoomba']];
  const nw = P ? 280 : 300, nh = 130, gap = (c.w - nw * 3) / 2;
  names.forEach(([n, s], i) => {
    const x = c.x + i * (nw + gap), y = c.y + c.h - nh - 30;
    const k = springU(u, a + 0.6 + i * 0.5, SPRING.bouncy);
    link(ctx, x + nw / 2, y, sx + sw / 2, sy + sh, E.outCubic(prog(u, a + 1.2 + i * 0.5, a + 2.2 + i * 0.5)), u);
    node(ctx, x, y, nw, nh, n, s, k);
  });
});

const dash = shotScene(20, 32, I, {
  img: 'dashboard', step: 'Watch', title: 'See every screen from one dashboard',
  body: 'Which screens are online, and what each one is playing.',
  keys: [[0, FULL], [2.5, (img) => focus(img, BOX.dashboard.players, L.card, 0.25)]],
  spots: [[3.2, 11.5, BOX.dashboard.players, 'Live status']],
});
const templates = shotScene(32, 38, I, {
  img: 'templates', step: 'Design', title: 'Start from 243 templates',
  body: 'Pick what the screen is for and get matching designs.',
  keys: [[0, FULL], [1.5, (img) => focus(img, BOX.templates.purpose, L.card, 0.15)]],
  spots: [[2, 5.6, BOX.templates.purpose]],
});
const studio = shotScene(38, 44, I, {
  img: 'studio', step: 'Design', title: 'Make it yours in the Studio',
  body: 'Change text, prices, images and colours, then preview.',
  keys: [[0, (img) => focus(img, BOX['studio-editor'].canvas, L.card, 0.2)], [3.5, (img) => focus(img, BOX['studio-editor'].canvas, L.card, 0.05)]],
  spots: [[1.2, 5.6, BOX['studio-editor'].canvas]],
});
const schedule = shotScene(44, 56, I, {
  img: 'schedule', step: 'Schedule', title: 'Choose what plays, where and when',
  body: 'Each row is a screen. The bar is what it will play, by day and time.',
  keys: [[0, FULL], [2.5, (img) => focus(img, BOX.schedule.grid, L.card, 0.08)]],
  spots: [[3.2, 11.5, BOX.schedule.bar, 'Menu all day']],
  mkeys: [[0, FULL], [2.5, (img) => focus(img, [0.19, 0.29, 0.45, 0.16], L.card, 0.05)]],
});

// Plays offline: the link to the server breaks, the screen keeps playing.
const offline = panelScene(56, 68, { step: 'Reliable', title: 'Keeps playing if the internet drops', body: 'Screens store their content and catch up when the connection is back.' }, (ctx, u, c) => {
  const a = 56;
  const sw = P ? 380 : 380, sh = 110;
  const sx = c.x + (c.w - sw) / 2, sy = c.y;
  const iw = P ? c.w : 820, ih = iw * 9 / 16;
  const ix = c.x + (c.w - iw) / 2, iy = c.y + c.h - ih;
  const broken = E.inOutCubic(prog(u, a + 4, a + 5.5));
  link(ctx, sx + sw / 2, sy + sh, ix + iw / 2, iy, 1, u, { broken });
  node(ctx, sx, sy, sw, sh, 'Server', null, 1, { accent: true });
  const map = screenCard(ctx, IMG.menu, [0.5, 0.5, 1], { x: ix, y: iy, w: iw, h: ih }, { radius: 14 });
  void map;
  const tk = springU(u, a + 6.5, SPRING.bouncy);
  if (tk > 0.01) {
    const t = 'Still playing', f = font(P ? 32 : 30, 700, MONO);
    ctx.font = f; const tw = ctx.measureText(t).width + 40;
    ctx.save(); ctx.globalAlpha = clamp(tk * 1.3);
    M.rrect(ctx, ix + 24, iy + 24, tw, 56, 28); ctx.fillStyle = C.accent; ctx.fill();
    ctx.fillStyle = C.accentInk; ctx.fillText(t, ix + 44, iy + 62);
    ctx.restore();
  }
});

const emergency = shotScene(68, 74, I, {
  img: 'emergency', step: 'Respond', title: 'Emergency messages in seconds',
  body: 'One click puts a warning on every screen.',
  keys: [[0, FULL], [1.2, (img) => focus(img, BOX.emergency.presets, L.card, 0.08)]],
  spots: [[1.8, 5.6, BOX.emergency.presets]],
  mkeys: [[0, FULL], [1.2, (img) => focus(img, [0.19, 0.21, 0.4, 0.32], L.card, 0.05)]],
});
const updates = shotScene(74, 80, I, {
  img: 'updates', step: 'Maintain', title: 'Updates install themselves overnight',
  body: 'The server and players update in a quiet window you choose.',
  keys: [[0, [0.5, 0, 1]], [1.5, [0.5, 0.75, 1]]],
});
const deploy = shotScene(80, 92, I, {
  img: 'deployments', step: 'Check', title: 'See what reached each screen',
  body: 'Every change is recorded. Made a mistake? Roll back with one click.',
  keys: [[0, FULL], [2.5, (img) => focus(img, BOX.deployments.table, L.card, 0.08)], [6.5, (img) => focus(img, BOX.deployments.rollback, L.card, 2.2)]],
  spots: [[3, 6.3, BOX.deployments.table], [7, 11.5, BOX.deployments.rollback, 'Roll back']],
  mkeys: [[0, FULL], [2.5, (img) => focus(img, [0.19, 0.27, 0.42, 0.25], L.card, 0.05)], [6.5, (img) => focus(img, BOX.deployments.rollback, L.card, 2.2)]],
});
const end = endScene(92, 96, { line: 'Digital signage on your own server.', next: 'Next: set up the cloud server' });

const SCENES = [hook, picture, dash, templates, studio, schedule, offline, emergency, updates, deploy, end];

const HITS = [
  [0, 'title', 'impact', { gain: 0.45 }],
  [0.3, 'line 2', 'pop', { pitch: 'A5', gain: 0.18 }],
  
  [8.6, 'site 1', 'blip', { pitch: 'D6' }], [9.1, 'site 2', 'blip', { pitch: 'F#6' }], [9.6, 'site 3', 'blip', { pitch: 'A6' }],
  [60, 'link breaks', 'thud', { pitch: 120, to: 60, gain: 0.3 }],
  [62.5, 'still playing', 'bell', { pitch: 'A5', gain: 0.2 }],
  [87, 'roll back', 'tick'],
  [92, 'end card', 'impact', { gain: 0.4 }], [92.8, 'logo', 'bell', { pitch: 'D6', gain: 0.25 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 92),
];

M.film({
  fonts: FONTS,
  samples: SAMPLES,
  images: {
    menu: '../shared/shots/player-menu.png', dashboard: '../shared/shots/dashboard.png', mDashboard: '../shared/shots/m-dashboard.png',
    templates: '../shared/shots/templates.png', mTemplates: '../shared/shots/m-templates.png', studio: '../shared/shots/studio-editor.png',
    schedule: '../shared/shots/schedule.png', mSchedule: '../shared/shots/m-schedule.png', emergency: '../shared/shots/emergency.png',
    updates: '../shared/shots/updates-auto.png', deployments: '../shared/shots/deployments.png',
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
