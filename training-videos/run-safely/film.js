// What's new 3: run it safely (75 s, 120 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, C, P, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, rows, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

let IMG = {};
const I = () => IMG;

const title = titleScene(0, 8, { kicker: "What's new, part 3 of 3", title: 'Run it safely', sub: 'Safer sign-in, the right alerts, and every change undoable.' });

const security = shotScene(8, 16, I, {
  img: 'security', step: 'Sign-in', title: 'Two-factor and single sign-on',
  body: 'Settings, Sign-in security: require two-factor sign-in, and add Microsoft, Google, Apple or Okta sign-in.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.58, 0.39, 0.42], L.card, 0.05)]],
  spots: [[2.5, 5, [0.2, 0.62, 0.37, 0.08], 'Two-factor'], [5, 7.6, [0.2, 0.82, 0.37, 0.16], 'Another account']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.6, 0.39, 0.3], L.card, 0.05)]],
});
const passkeys = shotScene(16, 24, I, {
  img: 'account', step: 'Sign-in', title: 'Passkeys instead of passwords',
  body: 'Your account: add a passkey for Face ID, Touch ID or Windows Hello. It counts as two-factor.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.59, 0.5, 0.39, 0.36], L.card, 0.08)]],
  spots: [[2.5, 4.8, [0.6, 0.52, 0.38, 0.13], 'Two-factor'], [4.8, 7.6, [0.6, 0.68, 0.38, 0.17], 'Passkeys']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.6, 0.52, 0.38, 0.33], L.card, 0.05)]],
});
const notifications = shotScene(24, 32, I, {
  img: 'notifications', step: 'Alerts', title: 'Alerts by email, Teams, Slack or SMS',
  body: 'Notifications: add a channel and choose what it hears: offline screens, health, emergencies, staff calls.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.79, 0.43], L.card, 0.05)]],
  spots: [[2.5, 7.6, [0.19, 0.2, 0.79, 0.43]]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.5, 0.3], L.card, 0.05)]],
});
const routes = shotScene(32, 42, I, {
  img: 'routes', step: 'Alert routing', title: 'The right people at the right time',
  body: 'Alert routing: business hours go to the team, nights and weekends go to the on-call phone.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.79, 0.68], L.card, 0.03)]],
  spots: [[2.5, 5.5, [0.2, 0.33, 0.37, 0.18], 'When'], [5.5, 7.6, [0.59, 0.31, 0.39, 0.14], 'Send to'], [7.6, 9.6, [0.2, 0.62, 0.37, 0.24], 'Only between']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.31, 0.78, 0.3], L.card, 0.05)]],
});
const twin = shotScene(42, 52, I, {
  img: 'twin', step: 'Floor plan', title: 'See every screen on the floor plan',
  body: 'Upload a plan and place each screen. Green is online, amber is showing something chosen now, red is offline.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.32, 0.56, 0.56], L.card, 0.03)]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.32, 0.35, 0.56], L.card, 0.03)]],
});
const history = shotScene(52, 62, I, {
  img: 'diff', step: 'Change history', title: 'See what changed, and undo it',
  body: 'Every save of a playlist, layout, schedule or setting is kept. Compare two versions, or restore one.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.46, 0.22, 0.52, 0.4], L.card, 0.05)]],
  spots: [[2.5, 6, [0.47, 0.46, 0.51, 0.15], 'Before and after'], [6, 9.6, [0.79, 0.413, 0.06, 0.04], 'Restore']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.47, 0.4, 0.51, 0.22], L.card, 0.05)]],
});
const trash = shotScene(62, 70, I, {
  img: 'trash', step: 'Recently deleted', title: 'Deleted by mistake? Restore it',
  body: 'Deleted media, layouts and playlists wait 30 days. Restore puts them back everywhere they were used.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.79, 0.2], L.card, 0.1)]],
  spots: [[2.5, 7.6, [0.795, 0.24, 0.065, 0.1], 'Restore']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.6, 0.22, 0.38, 0.14], L.card, 0.05)]],
});
const rules = shotScene(70, 78, I, {
  img: 'contentRules', step: 'Content rules', title: 'Keep content where it belongs',
  body: 'Content rules stop flagged content playing at some places and times, like alcohol near schools.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.36, 0.77, 0.16], L.card, 0.1)]],
  spots: [[2.5, 7.6, [0.2, 0.37, 0.77, 0.14]]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.37, 0.45, 0.14], L.card, 0.05)]],
});
const sentence = shotScene(78, 88, I, {
  img: 'sentence', step: 'Advertiser rules', title: 'Schedule from a sentence',
  body: 'Type what you want in plain words. Check what it understood, then create the schedule.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.28, 0.79, 0.36], L.card, 0.05)]],
  spots: [[2.5, 5.5, [0.2, 0.32, 0.76, 0.06]], [5.5, 9.6, [0.2, 0.46, 0.76, 0.16], 'Create this schedule']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.3, 0.5, 0.33], L.card, 0.05)]],
});
const search = shotScene(88, 96, I, {
  img: 'search', step: 'Quick search', title: 'Find anything with Ctrl+K',
  body: 'Players, layouts, schedules and groups, from any page.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.29, 0.11, 0.42, 0.27], L.card, 0.1)]],
  spots: [[2.5, 7.6, [0.29, 0.11, 0.42, 0.27]]],
});

const recap = panelScene(96, 112, { step: 'Recap', title: 'New for running it safely', body: 'Most are turned on in Settings, Features; sign-in security is always there.' }, (ctx, u, c) => {
  const items = ['Two-factor, SSO and passkeys', 'Alerts and alert routing', 'Floor plan of every screen', 'Change history with restore', 'Recently deleted for 30 days', 'Content rules and quick search'];
  rows(ctx, u, 96, c.x, 0, c.w, items.map((t, i) => [-0.4 + i * 0.4, t, 'ok']), { size: P ? 38 : 36, gap: P ? 130 : 112, box: c });
});
const end = endScene(112, 120, { line: 'Details in docs/USER_GUIDE.md', next: "That's what's new" });

const SCENES = [title, security, passkeys, notifications, routes, twin, history, trash, rules, sentence, search, recap, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  [58, 'restore', 'tick'], [66.5, 'trash restore', 'tick'],
  ...[0, 1, 2, 3, 4, 5].map((i) => [95.6 + i * 0.4, `tick ${i}`, 'blip', { pitch: ['Bb5', 'C6', 'D6', 'F6', 'G6', 'Bb6'][i], gain: 0.12 }]),
  [112, 'end card', 'impact', { gain: 0.35 }], [112.8, 'logo', 'bell', { pitch: 'Bb5', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 112),
];

const sh = (n) => `../shared/shots/${n}.png`;
M.film({
  fonts: FONTS, samples: SAMPLES,
  images: {
    security: sh('n-security'), account: sh('n-account'), notifications: sh('n-notifications'), routes: sh('n-alert-routes'),
    twin: sh('n-twin'), diff: sh('n-history-diff'), trash: sh('n-trash'), contentRules: sh('n-content-rules'),
    sentence: sh('n-sentence'), search: sh('n-search'),
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
