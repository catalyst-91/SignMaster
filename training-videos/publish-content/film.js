// Create and publish content (90 s, 144 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, BOX, C, P, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, rows, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

let IMG = {};
const I = () => IMG;
const st = (n) => `Step ${n} of 6`;
const B = BOX;

const title = titleScene(0, 8, { kicker: 'Part 4 of 4', title: 'Create and publish content', sub: 'From a template to every screen in a few minutes.' });

const media = shotScene(8, 24, I, {
  img: 'media', step: st(1), title: 'Upload your media',
  body: 'Drag images, videos and PDFs into the Media library. Videos are converted for every player.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.25, 0.79, 0.43], L.card, 0.05)]],
  spots: [[2.5, 8, B.media.drop, 'Drop files here'], [8, 15.6, B.media.tile]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.25, 0.4, 0.43], L.card, 0.05)]],
});

const tpl = shotScene(24, 32, I, {
  img: 'templates', step: st(2), title: 'Pick a template',
  body: 'In the Studio, choose what the screen is for to see matching designs.',
  keys: [[0, FULL], [1.5, (img) => focus(img, B.templates.purpose, L.card, 0.15)]],
  spots: [[2, 7.6, B.templates.purpose]],
  mkeys: [[0, FULL], [1.5, (img) => focus(img, [0.2, 0.28, 0.42, 0.12], L.card, 0.1)]],
});
const tplCreate = shotScene(32, 40, I, {
  img: 'tplCreate', step: st(2), title: 'Name it and open it', follow: true,
  body: 'Give the layout a name, then Create and open.',
  keys: [[0, (img) => focus(img, B['template-create'].modal, L.card, 0.15)]],
  spots: [[1, 4.5, [0.31, 0.12, 0.38, 0.09], 'Name'], [4.5, 7.6, B['template-create'].create]],
});

const studio = shotScene(40, 60, I, {
  img: 'studio', step: st(3), title: 'Edit it in the Studio',
  body: 'Add text, images and widgets from the left. Click anything on the canvas to change it. Preview shows it as a screen will.',
  keys: [[0, FULL], [1.5, (img) => focus(img, [0, 0.07, 0.42, 0.77], L.card, 0.02)], [7, (img) => focus(img, B['studio-editor'].canvas, L.card, 0.05)], [14, (img) => focus(img, [0.62, 0.0, 0.38, 0.3], L.card, 0.02)]],
  spots: [[2, 6.8, B['studio-editor'].elements, 'Elements'], [7.5, 13.6, B['studio-editor'].canvas], [14.5, 19.6, B['studio-editor'].preview, 'Preview']],
});

const playlists = shotScene(60, 72, I, {
  img: 'playlists', step: st(4), title: 'Make a playlist (optional)',
  body: 'Put images, videos and layouts in order. Each plays for its own time, then the next.',
  keys: [[0, FULL], [2, (img) => focus(img, [0.55, 0.08, 0.45, 0.32], L.card, 0.02)]],
  spots: [[2.5, 11.6, B.playlists.new, 'New playlist']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.6, 0.08, 0.4, 0.3], L.card, 0.02)]],
});

const sched = shotScene(72, 92, I, {
  img: 'schedModal', step: st(5), title: 'Schedule it', follow: true,
  body: 'Schedule, New schedule. Choose what to show, which screens and which days.',
  keys: [[0, (img) => focus(img, B['schedule-modal'].modal, L.card, 0.05)]],
  spots: [[1, 4.5, B['schedule-modal'].what, 'What to show'], [4.5, 8, B['schedule-modal'].layout, 'Layout'], [8, 11.5, B['schedule-modal'].players, 'Screens'], [11.5, 15.5, B['schedule-modal'].days, 'Days'], [15.5, 19.6, B['schedule-modal'].create]],
});
const week = shotScene(92, 104, I, {
  img: 'schedule', step: st(5), title: 'Check the week',
  body: 'Each row is a screen, in its own time zone. Double-click a lane to add more.',
  keys: [[0, FULL], [2, (img) => focus(img, B.schedule.grid, L.card, 0.08)]],
  spots: [[2.5, 11.6, B.schedule.bar, 'Menu all day']],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.29, 0.45, 0.16], L.card, 0.05)]],
});

const onscreen = shotScene(104, 112, I, {
  img: 'menu', step: st(6), title: 'It\'s on the screen',
  body: 'Saved changes reach the screens within seconds.',
  keys: [[0, FULL], [6, [0.5, 0.5, 0.88]]],
  mkeys: [[0, [0.27, 0.5, 1]], [6, [0.3, 0.5, 1]]],
});
const deploy = shotScene(112, 120, I, {
  img: 'deployments', step: st(6), title: 'Roll back if you need to',
  body: 'Deployments lists every change. One click goes back to an earlier version.',
  keys: [[0, (img) => focus(img, B.deployments.table, L.card, 0.08)]],
  spots: [[1.5, 7.6, B.deployments.rollback, 'Roll back']],
  mkeys: [[0, (img) => focus(img, [0.6, 0.27, 0.38, 0.25], L.card, 0.05)]],
});

const emergency = shotScene(120, 132, I, {
  img: 'emergency', step: 'In an emergency', title: 'Override every screen at once',
  body: 'Emergency messages: pick a preset and it shows on every screen within seconds.',
  keys: [[0, FULL], [2, (img) => focus(img, B.emergency.presets, L.card, 0.08)]],
  spots: [[2.5, 11.6, B.emergency.presets]],
  mkeys: [[0, FULL], [2, (img) => focus(img, [0.19, 0.21, 0.4, 0.32], L.card, 0.05)]],
});

const recap = panelScene(132, 140, { step: 'Recap', title: 'That\'s the whole loop', body: 'Change it any time: screens update on their own.' }, (ctx, u, c) => {
  const items = ['Upload media', 'Pick a template', 'Edit in the Studio', 'Playlist (optional)', 'Schedule it', 'Check the screen'];
  rows(ctx, u, 132, c.x, 0, c.w, items.map((t, i) => [-0.4 + i * 0.4, t, 'ok']), { size: P ? 40 : 38, gap: P ? 130 : 112, box: c });
});

const end = endScene(140, 144, { line: 'Questions? See docs/USER_GUIDE.md', next: 'You\'re ready to go' });

const SCENES = [title, media, tpl, tplCreate, studio, playlists, sched, week, onscreen, deploy, emergency, recap, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  [104, 'on screen', 'bell', { pitch: 'D6', gain: 0.2 }],
  [113.5, 'roll back', 'tick'],
  ...[0, 1, 2, 3, 4, 5].map((i) => [131.6 + i * 0.4, `tick ${i}`, 'blip', { pitch: ['D6', 'E6', 'F#6', 'A6', 'B6', 'D7'][i], gain: 0.12 }]),
  [140, 'end card', 'impact', { gain: 0.35 }], [140.8, 'logo', 'bell', { pitch: 'D6', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 140),
];

M.film({
  fonts: FONTS, samples: SAMPLES,
  images: {
    media: '../shared/shots/media.png', templates: '../shared/shots/templates.png', tplCreate: '../shared/shots/template-create.png',
    studio: '../shared/shots/studio-editor.png', playlists: '../shared/shots/playlists.png', schedModal: '../shared/shots/schedule-modal.png',
    schedule: '../shared/shots/schedule.png', menu: '../shared/shots/player-menu.png', deployments: '../shared/shots/deployments.png',
    emergency: '../shared/shots/emergency.png',
  },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
