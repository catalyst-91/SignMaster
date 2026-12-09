// Connect and pair a player (60 s, 96 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, BOX, C, P, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, node, link, terminal, chips, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

const { springU, SPRING, E, prog } = M;
let IMG = {};
const I = () => IMG;
const st = (n) => `Step ${n} of 5`;

const title = titleScene(0, 8, { kicker: 'Part 3 of 4', title: 'Connect a screen at any site', sub: 'Pair one screen with a code, or enrol many at once.' });

const novpn = panelScene(8, 16, { step: 'How it connects', title: 'No VPN needed', body: 'Players only make outgoing HTTPS connections. No port forwarding or fixed IP address.' }, (ctx, u, c) => {
  const a = 8, nw = P ? 600 : 420, nh = 150;
  const x1 = P ? c.x + (c.w - nw) / 2 : c.x, y1 = P ? c.y + 60 : c.y + (c.h - nh) / 2;
  const x2 = P ? x1 : c.x + c.w - nw, y2 = P ? c.y + c.h - nh - 60 : y1;
  node(ctx, x1, y1, nw, nh, 'Screen at a site', 'any internet', springU(u, a - 0.6, SPRING.bouncy));
  link(ctx, P ? x1 + nw / 2 : x1 + nw, P ? y1 + nh : y1 + nh / 2, P ? x2 + nw / 2 : x2, P ? y2 : y2 + nh / 2, E.outCubic(prog(u, a + 0.4, a + 1.6)), u, { label: 'HTTPS, outgoing' });
  node(ctx, x2, y2, nw, nh, 'Your server', 'signage.example.com', springU(u, a + 1.2, SPRING.bouncy), { accent: true });
});

const install = panelScene(16, 28, { step: st(1), title: 'Install the player app', body: 'Get it from the latest release. Each platform has a guide in docs/install.' }, (ctx, u, c) => {
  chips(ctx, u, 16, c.x, c.y + (P ? 260 : 220), c.w, ['Windows', 'Linux', 'Raspberry Pi', 'Android', 'Samsung Tizen', 'LG webOS', 'BrightSign', 'Web browser'], { stagger: 0.35 });
});

const address = shotScene(28, 40, I, {
  img: 'setup', step: st(2), title: 'Enter your server address',
  body: 'Type https://signage.example.com with no port number, then choose Connect.',
  keys: [[0, FULL], [2, (img) => focus(img, BOX['player-setup'].card, L.card, 0.25)]],
  spots: [[2.5, 7.5, BOX['player-setup'].input, 'Your address'], [7.5, 11.6, BOX['player-setup'].connect]],
});

const code = shotScene(40, 52, I, {
  img: 'code', step: st(3), title: 'Note the pairing code',
  body: 'The screen shows an eight-character code. It lasts 15 minutes.',
  keys: [[0, FULL], [2, (img) => focus(img, BOX['player-code'].code, L.card, 0.3)]],
  spots: [[2.5, 11.6, BOX['player-code'].code]],
});

const pair = shotScene(52, 64, I, {
  img: 'pair', step: st(4), title: 'Pair it in the dashboard', follow: true,
  body: 'Players, Pair a player. Type the code, name the screen and pick its site.',
  keys: [[0, FULL], [1.5, (img) => focus(img, BOX['pair-modal'].modal, L.card, 0.1)]],
  spots: [[2, 5, BOX['pair-modal'].code, 'Code'], [5, 8, BOX['pair-modal'].name, 'Name'], [8, 10.5, BOX['pair-modal'].site, 'Site'], [10.2, 11.6, BOX['pair-modal'].pair]],
});

const online = shotScene(64, 72, I, {
  img: 'players', step: st(5), title: 'It\'s online',
  body: 'The screen appears in Players and starts checking in every 30 seconds.',
  keys: [[0, FULL], [1.5, (img) => focus(img, BOX.players.table, L.card, 0.08)]],
  spots: [[2, 7.6, BOX.players.table]],
  mkeys: [[0, FULL], [1.5, (img) => focus(img, [0.19, 0.25, 0.42, 0.27], L.card, 0.05)]],
});

const enrol = shotScene(72, 80, I, {
  img: 'enrol', step: 'Many screens?', title: 'Use an enrolment key',
  body: 'Integrations, Bulk provisioning, Create enrolment key. Pick the site and groups.',
  keys: [[0, (img) => focus(img, BOX['enrolment-modal'].modal, L.card, 0.08)]],
  spots: [[1, 7.6, BOX['enrolment-modal'].modal]],
});

const json = panelScene(80, 88, { step: 'Many screens?', title: 'Give each player the key', body: 'Screens with this file pair themselves on first start, already in the right site.' }, (ctx, u, c) => {
  terminal(ctx, u, 80, c, [
    [-0.3, '{', 'out'],
    [0.2, '  "server": "https://signage.example.com",', 'out'],
    [0.8, '  "enrollment_key": "sme_paste_the_key_here"', 'out'],
    [1.2, '}', 'out'],
    [2.6, 'Android, Tizen, webOS and BrightSign: build packages', 'note'],
    [3.2, 'with the address and key inside (see the guide).', 'note'],
  ], { title: P ? 'player.json' : 'C:\\ProgramData\\SIGNMASTER\\player.json' });
});

const end = endScene(88, 96, { line: 'Screens keep playing if a site\'s internet drops.', next: 'Next: create and publish content' });

const SCENES = [title, novpn, install, address, code, pair, online, enrol, json, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  ...[0, 1, 2, 3, 4, 5, 6, 7].map((i) => [16 + i * 0.35, `chip ${i}`, 'blip', { pitch: ['D6', 'E6', 'F#6', 'A6', 'B6', 'D7', 'E7', 'F#7'][i], gain: 0.12 }]),
  [66, 'online', 'bell', { pitch: 'D6', gain: 0.2 }],
  [88, 'end card', 'impact', { gain: 0.35 }], [88.8, 'logo', 'bell', { pitch: 'A5', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 88),
];

M.film({
  fonts: FONTS, samples: SAMPLES,
  images: {
    setup: '../shared/shots/player-setup.png', code: '../shared/shots/player-code.png', pair: '../shared/shots/pair-modal.png',
    players: '../shared/shots/players.png', enrol: '../shared/shots/enrolment-modal.png',
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
