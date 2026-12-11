// What's new 1: venues and screen setup (75 s, 120 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, C, P, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, rows, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

let IMG = {};
const I = () => IMG;

const title = titleScene(0, 8, { kicker: "What's new, part 1 of 3", title: 'Venues and screen setup', sub: 'Room signs, wayfinding, and screens that set themselves up.' });

const bookings = shotScene(8, 18, I, {
  img: 'bookings', step: 'Venue events', title: 'Bookings fill the room signs',
  body: 'Turn on Venue Event Mode in Settings, add rooms, then add bookings. It warns you about clashes.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.18, 0.79, 0.72], L.card, 0.03)]],
  spots: [[2.5, 5.5, [0.19, 0.18, 0.79, 0.16], 'Things to check'], [5.5, 9.6, [0.19, 0.58, 0.79, 0.31]]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.58, 0.4, 0.31], L.card, 0.05)]],
});
const booking = shotScene(18, 26, I, {
  img: 'bookingModal', step: 'Venue events', title: 'A booking takes a minute', follow: true,
  body: 'Client, event, logo, rooms and times. Screens pick it up straight away.',
  keys: [[0, (img) => focus(img, [0.18, 0.06, 0.64, 0.57], L.card, 0.05)]],
  spots: [[1, 4.5, [0.19, 0.31, 0.6, 0.09], 'Rooms'], [4.5, 7.6, [0.85, 0.57, 0.1, 0.05]]],
});
const door = shotScene(26, 34, I, {
  img: 'door', screen: true, step: 'Venue events', title: 'Door screens show who is in the room',
  body: 'Make a player a door screen for one room. It shows the booking, the logo and the times.',
  keys: [[0, [0.44, 0.5, 1]], [5, [0.42, 0.5, 0.84]]], mkeys: [[0, FULL], [5, [0.4, 0.5, 0.8]]],
});
const wayfinding = shotScene(34, 42, I, {
  img: 'wayfinding', screen: true, step: 'Venue events', title: 'Wayfinding points the way',
  body: "Foyer screens list today's events with arrows to each room, lift or stairs.",
  keys: [[0, [0.44, 0.5, 1]], [5, [0.4, 0.4, 0.8]]], mkeys: [[0, FULL], [5, [0.5, 0.4, 0.88]]],
});
const setup = shotScene(42, 54, I, {
  img: 'setupPanel', screen: true, step: 'Screen setup', title: 'Set up a screen from the screen',
  body: 'Press Ctrl+Alt+S on the player and enter its PIN. Choose the way it is turned; a test pattern checks it. Here, a TV mounted upside down.',
  keys: [[0, [0.44, 0.5, 1]], [3, (img) => focus(img, [0.02, 0.1, 0.4, 0.82], L.card, 0.02)]],
  spots: [[3.5, 7.5, [0.03, 0.37, 0.14, 0.05], 'Upside down'], [7.5, 11.6, [0.41, 0.29, 0.17, 0.13], 'This way up']],
  mkeys: [[0, FULL], [3, [0.3, 0.45, 0.6]]],
});
const remote = shotScene(54, 64, I, {
  img: 'playersSetup', step: 'Screen setup', title: 'Or change it from the dashboard',
  body: 'Players, Screen setup shows what the screen set on itself. Lock it with a PIN, or push a change.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.46, 0.22, 0.52, 0.6], L.card, 0.03)]],
  spots: [[2.5, 5.5, [0.48, 0.27, 0.48, 0.05], 'Set on the screen'], [5.5, 9.6, [0.48, 0.69, 0.5, 0.08], 'Change it from here']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.47, 0.27, 0.5, 0.5], L.card, 0.05)]],
});
const profiles = shotScene(64, 72, I, {
  img: 'profiles', step: 'Failover', title: 'A standby server takes over',
  body: 'Settings, Server profiles: give players a second address. If the first stops answering, they switch.',
  keys: [[0, [0.5, 0.3, 1]], [4, [0.5, 0.45, 1]]],
  spots: [[2, 7.6, [0.04, 0.48, 0.96, 0.13], 'Primary and secondary']],
});
const walls = shotScene(72, 80, I, {
  img: 'walls', step: 'Screen walls', title: 'Span one layout across screens',
  body: 'Screen walls join several players into one big picture, like a row of menu boards.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.79, 0.27], L.card, 0.1)]],
  spots: [[2.5, 7.6, [0.2, 0.22, 0.22, 0.22], '3 screens']],
});
const show = shotScene(80, 88, I, {
  img: 'displays', step: 'Show this now', title: 'Take over a screen for a while',
  body: 'Displays: pick screens and show something now for a set time, then they go back to the schedule.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.18, 0.79, 0.32], L.card, 0.05)]],
  spots: [[2.5, 7.6, [0.5, 0.195, 0.13, 0.05], 'Show something now']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.5, 0.19, 0.48, 0.1], L.card, 0.05)]],
});
const blank = shotScene(88, 98, I, {
  img: 'blank', step: 'Kill switch', title: 'Blank screens in seconds',
  body: 'Wrong price on air? Emergency messages, Blank screens. It works even with every other feature off.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.3, 0.06, 0.39, 0.6], L.card, 0.08)]],
  spots: [[2.5, 6, [0.32, 0.46, 0.35, 0.06], 'Reason'], [6, 9.6, [0.59, 0.6, 0.09, 0.05], 'Blank screens']],
});

const recap = panelScene(98, 112, { step: 'Recap', title: 'New for venues and screens', body: 'Each one is turned on in Settings, Features, when you need it.' }, (ctx, u, c) => {
  const items = ['Room bookings and door screens', 'Wayfinding with arrows', 'Screen setup on the screen', 'Standby server failover', 'Screen walls and Show this now', 'Kill switch'];
  rows(ctx, u, 98, c.x, 0, c.w, items.map((t, i) => [-0.4 + i * 0.4, t, 'ok']), { size: P ? 38 : 36, gap: P ? 130 : 112, box: c });
});
const end = endScene(112, 120, { line: 'Details in docs/USER_GUIDE.md', next: 'Next: engage people at the screen' });

const SCENES = [title, bookings, booking, door, wayfinding, setup, remote, profiles, walls, show, blank, recap, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  [26.5, 'door', 'bell', { pitch: 'C6', gain: 0.18 }],
  [94, 'blank', 'tick'],
  ...[0, 1, 2, 3, 4, 5].map((i) => [97.6 + i * 0.4, `tick ${i}`, 'blip', { pitch: ['C6', 'D6', 'E6', 'G6', 'A6', 'C7'][i], gain: 0.12 }]),
  [112, 'end card', 'impact', { gain: 0.35 }], [112.8, 'logo', 'bell', { pitch: 'C6', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 112),
];

const sh = (n) => `../shared/shots/${n}.png`;
M.film({
  fonts: FONTS, samples: SAMPLES,
  images: {
    bookings: sh('n-venue-bookings'), bookingModal: sh('n-venue-booking-modal'), door: sh('n-venue-door'), wayfinding: sh('n-venue-wayfinding'),
    setupPanel: sh('n-setup-panel-turned'), playersSetup: sh('n-players-setup'), profiles: sh('n-settings-profiles'), walls: sh('n-walls'),
    displays: sh('n-displays'), blank: sh('n-blank'),
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
