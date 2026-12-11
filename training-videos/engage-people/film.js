// What's new 2: engage people at the screen (75 s, 120 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, C, P, L, run, transitionHits, shotScene, phoneScene, titleScene, endScene, panelScene, rows, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

let IMG = {};
const I = () => IMG;

const title = titleScene(0, 8, { kicker: "What's new, part 2 of 3", title: 'Engage people at the screen', sub: 'Queues, phones, polls and screens that respond.' });

const qphone = phoneScene(8, 16, I, {
  img: 'queuePhone', zoom: [0, 0.02, 1, 0.27], step: 'Queues', title: 'Take a number on a phone',
  body: 'People scan the code on the screen and get a number. The page shows their place and updates itself.',
  spots: [[2, 7.6, [0.03, 0.17, 0.5, 0.07], 'Your number']],
});
const queues = shotScene(16, 26, I, {
  img: 'queues', step: 'Queues', title: 'Staff call the next number',
  body: 'Queues and staff calls: make a queue, then press Call next. Every screen showing it updates.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.58, 0.6, 0.3], L.card, 0.05)]],
  spots: [[2.5, 6, [0.2, 0.65, 0.14, 0.08], 'Now serving'], [6, 9.6, [0.36, 0.665, 0.085, 0.045], 'Call next']],
});
const qscreen = shotScene(26, 34, I, {
  img: 'queueScreen', screen: true, step: 'Queues', title: 'The screen shows who is next',
  body: 'Add a data widget for the queue to any layout. It changes the moment staff call a number.',
  keys: [[0, [0.44, 0.5, 1]], [5, [0.4, 0.35, 0.8]]], mkeys: [[0, FULL], [5, [0.4, 0.4, 0.8]]],
});
const callStaff = shotScene(34, 44, I, {
  img: 'callStaff', screen: true, step: 'Call staff', title: 'A button to ask for help',
  body: 'Give a touch element the Call staff action. Staff see it on the Queues page and get an alert.',
  keys: [[0, [0.44, 0.5, 1]], [3, [0.45, 0.7, 0.78]]],
  spots: [[3.5, 9.6, [0.25, 0.77, 0.51, 0.17], 'Staff have been called']],
  mkeys: [[0, FULL], [3, [0.5, 0.7, 0.8]]],
});
const hscreen = shotScene(44, 50, I, {
  img: 'handoffScreen', screen: true, step: 'Phone handoff', title: 'Scan what is on the screen',
  body: 'A QR element with the data {handoff} links to whatever the screen is showing right now.',
  keys: [[0, [0.44, 0.5, 1]], [3, [0.6, 0.6, 0.75]]], mkeys: [[0, FULL], [3, [0.6, 0.6, 0.75]]],
});
const hphone = phoneScene(50, 58, I, {
  img: 'handoffPhone', zoom: [0, 0.01, 1, 0.33], step: 'Phone handoff', title: 'The offer opens on the phone',
  body: 'Set a title, text and link for each layout. People take it with them.',
  spots: [[2, 7.6, [0.03, 0.27, 0.94, 0.06], 'Open']],
});
const polls = shotScene(58, 66, I, {
  img: 'polls', step: 'Live polls', title: 'Ask the room a question',
  body: 'Live polls: one vote per phone, results live on screen.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.6, 0.2, 0.38, 0.25], L.card, 0.15)]],
  spots: [[2.5, 7.6, [0.6, 0.27, 0.36, 0.16], 'Results']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.6, 0.27, 0.36, 0.16], L.card, 0.1)]],
});
const pphone = phoneScene(66, 72, I, {
  img: 'pollPhone', zoom: [0, 0.01, 1, 0.42], step: 'Live polls', title: 'Vote from a phone',
  body: 'Scan, tap an answer, done. Nobody signs in.',
  spots: [[1.5, 5.6, [0.03, 0.15, 0.94, 0.26]]],
});
const beacons = shotScene(72, 82, I, {
  img: 'beacons', step: 'Beacons', title: 'Greet a badge or card nearby',
  body: 'When a Bluetooth beacon comes close to a screen, show chosen content for a few minutes.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.79, 0.45], L.card, 0.03)]],
  spots: [[2.5, 6, [0.46, 0.24, 0.26, 0.07], 'Beacon ID'], [6, 9.6, [0.2, 0.47, 0.76, 0.13], 'On screens']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.2, 0.2, 0.5, 0.3], L.card, 0.05)]],
});
const controls = shotScene(82, 90, I, {
  img: 'controls', step: 'Voice and swipes', title: 'Swipe or speak to a screen',
  body: 'Players, Playback: swipe for next or back, or say "next", "back" and "help".',
  keys: [[0, FULL], [2, (img) => focus(img, [0.48, 0.66, 0.5, 0.33], L.card, 0.03)]],
  spots: [[2.5, 7.6, [0.49, 0.94, 0.5, 0.06], 'Swipes and voice']],
});
const theme = shotScene(90, 102, I, {
  img: 'theme', step: 'Theme and ambient', title: 'Brand colours and quiet hours',
  body: 'Pick theme colours once and layouts follow. Ambient mode shows calm, dimmed content at quiet times.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.2, 0.39, 0.78], L.card, 0.05)], [6, (img) => focus(img, [0.59, 0.2, 0.39, 0.7], L.card, 0.05)]],
  spots: [[2.5, 5.6, [0.2, 0.34, 0.37, 0.6], 'Theme colours'], [6.5, 11.6, [0.6, 0.73, 0.37, 0.07], 'Brightness']],
});

const recap = panelScene(102, 112, { step: 'Recap', title: 'New ways to engage', body: 'Turn each one on in Settings, Features.' }, (ctx, u, c) => {
  const items = ['Queues on phones and screens', 'Call staff from a touch screen', 'Phone handoff', 'Live polls', 'Beacons, voice and swipes', 'Theme colours and ambient mode'];
  rows(ctx, u, 102, c.x, 0, c.w, items.map((t, i) => [-0.4 + i * 0.4, t, 'ok']), { size: P ? 38 : 36, gap: P ? 130 : 112, box: c });
});
const end = endScene(112, 120, { line: 'Details in docs/USER_GUIDE.md', next: 'Next: run it safely' });

const SCENES = [title, qphone, queues, qscreen, callStaff, hscreen, hphone, polls, pphone, beacons, controls, theme, recap, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  [22, 'call next', 'tick'], [26.5, 'served', 'bell', { pitch: 'E6', gain: 0.2 }],
  [37.5, 'help', 'bell', { pitch: 'B5', gain: 0.18 }],
  ...[0, 1, 2, 3, 4, 5].map((i) => [101.6 + i * 0.4, `tick ${i}`, 'blip', { pitch: ['E6', 'F#6', 'G6', 'A6', 'B6', 'E7'][i], gain: 0.12 }]),
  [112, 'end card', 'impact', { gain: 0.35 }], [112.8, 'logo', 'bell', { pitch: 'E6', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 112),
];

const sh = (n) => `../shared/shots/${n}.png`;
M.film({
  fonts: FONTS, samples: SAMPLES,
  images: {
    queuePhone: sh('n-queue-phone'), queues: sh('n-queues'), queueScreen: sh('n-queue-screen'), callStaff: sh('n-call-staff'),
    handoffScreen: sh('n-handoff-screen'), handoffPhone: sh('n-handoff-phone'), polls: sh('n-polls'), pollPhone: sh('n-poll-phone'),
    beacons: sh('n-beacons'), controls: sh('n-controls'), theme: sh('n-theme'),
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
