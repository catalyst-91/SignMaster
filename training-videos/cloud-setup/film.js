// Set up the cloud server (90 s, 144 beats at 96 bpm). Plan: docs/shotlist.md.
import { M, BOX, C, P, L, run, transitionHits, shotScene, titleScene, endScene, panelScene, node, link, terminal, rows, focus, FULL, FONTS, SAMPLES } from '../shared/kit.js';

const { springU, SPRING, E, prog } = M;
let IMG = {};
const I = () => IMG;
const N = 7;
const st = (n) => `Step ${n} of ${N}`;
const rowW = (c) => c.w;

const title = titleScene(0, 8, { kicker: 'Part 2 of 4', title: 'Set up your server in the cloud', sub: 'About 30 minutes. Works on Oracle Cloud, AWS, Azure, DigitalOcean and others.' });

const need = panelScene(8, 20, { step: 'Before you start', title: 'What you need', body: 'Oracle Cloud\'s free tier covers the server for most installations.' }, (ctx, u, c) => {
  rows(ctx, u, 8, c.x, 0, rowW(c), [
    [-0.4, 'A Linux cloud server', 'ok', 'Ubuntu 24.04'],
    [0.6, 'A domain name', 'ok', 'signage.example.com'],
    [1.6, 'Docker', 'ok', 'free'],
  ], { box: c });
});

const create = panelScene(20, 36, { step: st(1), title: 'Create the server', body: 'In Oracle Cloud: Compute, Instances, Create instance. Download the SSH key it gives you.' }, (ctx, u, c) => {
  rows(ctx, u, 20, c.x, 0, rowW(c), [
    [-0.4, 'Shape: VM.Standard.A1.Flex', 'dot', 'Always Free'],
    [0.8, '2 OCPU, 12 GB memory', 'dot'],
    [2.0, 'Image: Ubuntu 24.04', 'dot'],
    [3.2, 'Public IPv4 address: on', 'dot'],
  ], { box: c });
});

const firewall = panelScene(36, 52, { step: st(2), title: 'Open the firewall', body: 'On Oracle, open the ports in the subnet\'s security list and with iptables on the server. Don\'t use ufw.' }, (ctx, u, c) => {
  rows(ctx, u, 36, c.x, 0, rowW(c), [
    [-0.4, 'Port 80 (TCP)', 'ok', 'open'],
    [0.8, 'Port 443 (TCP and UDP)', 'ok', 'open'],
    [2.4, 'Port 8080', 'no', 'keep closed'],
    [3.4, 'Port 8089', 'no', 'keep closed'],
  ], { box: c });
});

const docker = panelScene(52, 64, { step: st(3), title: 'Install Docker', body: 'Connect with SSH as the ubuntu user, then run these two commands.' }, (ctx, u, c) => {
  terminal(ctx, u, 52, c, [
    [-0.3, 'curl -fsSL https://get.docker.com | sudo sh'],
    [3.5, 'sudo usermod -aG docker ubuntu && newgrp docker'],
    [7.5, 'docker run --rm hello-world', 'cmd'],
    [9.5, 'Hello from Docker!', 'out'],
  ]);
});

const domain = panelScene(64, 76, { step: st(4), title: 'Point your domain at it', body: 'At your DNS provider, add an A record with the server\'s public IP address.' }, (ctx, u, c) => {
  const a = 64, nw = P ? 600 : 470, nh = 150;
  const x1 = P ? c.x + (c.w - nw) / 2 : c.x, y1 = P ? c.y + 80 : c.y + (c.h - nh) / 2;
  const x2 = P ? x1 : c.x + c.w - nw, y2 = P ? c.y + c.h - nh - 80 : y1;
  node(ctx, x1, y1, nw, nh, 'signage.example.com', 'A record', springU(u, a - 0.6, SPRING.bouncy));
  link(ctx, P ? x1 + nw / 2 : x1 + nw, P ? y1 + nh : y1 + nh / 2, P ? x2 + nw / 2 : x2, P ? y2 : y2 + nh / 2, E.outCubic(prog(u, a + 0.6, a + 2)), u);
  node(ctx, x2, y2, nw, nh, 'Your server', '203.0.113.10', springU(u, a + 1.6, SPRING.bouncy), { accent: true });
});

const start = panelScene(76, 88, { step: st(5), title: 'Start SIGNMASTER', body: 'Download the three files from the guide, put your domain in .env, then start it.' }, (ctx, u, c) => {
  terminal(ctx, u, 76, c, [
    [-0.3, 'mkdir -p ~/signmaster && cd ~/signmaster'],
    [1.6, 'Download docker-compose.yml, Caddyfile and .env (see the guide)', 'note'],
    [3.0, 'nano .env'],
    [4.4, 'SIGNMASTER_DOMAIN=signage.example.com', 'out'],
    [6.0, 'docker compose up -d'],
    [8.6, 'Container cloud-signmaster-1  Started', 'out'],
    [9.0, 'Container cloud-caddy-1  Started', 'out'],
  ]);
});

const https = panelScene(88, 96, { step: st(5), title: 'HTTPS is automatic', body: 'Caddy gets the certificate and renews it. Only ports 80 and 443 face the internet.' }, (ctx, u, c) => {
  const a = 88, nw = P ? 560 : 330, nh = 150;
  const xs = P ? [0, 0, 0].map(() => c.x + (c.w - nw) / 2) : [c.x, c.x + (c.w - nw) / 2, c.x + c.w - nw];
  const ys = P ? [c.y + 30, c.y + (c.h - nh) / 2, c.y + c.h - nh - 30] : [0, 0, 0].map(() => c.y + (c.h - nh) / 2);
  const items = [['Screens', 'and browsers'], ['Caddy', 'HTTPS on 443'], ['SIGNMASTER', 'private, 8080']];
  items.forEach(([t, s], i) => {
    node(ctx, xs[i], ys[i], nw, nh, t, s, springU(u, a - 0.6 + i * 0.7, SPRING.bouncy), { accent: i === 2 });
    if (i < 2) {
      const p = E.outCubic(prog(u, a + 0.2 + i * 0.7, a + 1 + i * 0.7));
      if (P) link(ctx, xs[i] + nw / 2, ys[i] + nh, xs[i + 1] + nw / 2, ys[i + 1], p, u);
      else link(ctx, xs[i] + nw, ys[i] + nh / 2, xs[i + 1], ys[i + 1] + nh / 2, p, u);
    }
  });
});

const admin = shotScene(96, 112, I, {
  img: 'setup', step: st(6), title: 'Create the administrator',
  body: 'Open https://signage.example.com and create the administrator account straight away.',
  keys: [[0, FULL], [2.5, (img) => focus(img, BOX.setup.form, L.card, 0.15)]],
  spots: [[3, 10, BOX.setup.form], [10, 15.6, BOX.setup.create, 'Create administrator']],
});

const care = panelScene(112, 128, { step: st(7), title: 'Back up and update', body: 'Copy backups off the server. System, Updates tells you when a new release is out.' }, (ctx, u, c) => {
  terminal(ctx, u, 112, c, [
    [-0.3, 'Back up, including media', 'note'],
    [0.6, 'docker compose exec signmaster signmaster backup --media'],
    [6.0, 'Update to the latest release', 'note'],
    [6.9, 'docker compose pull && docker compose up -d'],
  ]);
});

const recap = panelScene(128, 140, { step: 'Recap', title: 'Your server is ready', body: 'Next, connect the screens at your sites.' }, (ctx, u, c) => {
  const items = ['Create the server', 'Open ports 80 and 443', 'Install Docker', 'Point your domain', 'docker compose up -d', 'Create the administrator', 'Back up and update'];
  rows(ctx, u, 128, c.x, 0, c.w, items.map((t, i) => [-0.4 + i * 0.45, t, 'ok']), { size: P ? 36 : 34, gap: P ? 124 : 96, box: c });
});

const end = endScene(140, 144, { line: 'Full guide: docs/install/oracle-cloud.md', next: 'Next: connect a screen' });

const SCENES = [title, need, create, firewall, docker, domain, start, https, admin, care, recap, end];
const HITS = [
  [0, 'title', 'impact', { gain: 0.4 }],
  [52, 'type 1', 'type', { len: 1.6 }], [55.5, 'type 2', 'type', { len: 1.6 }], [59.5, 'type 3', 'type', { len: 0.9 }],
  [76, 'type mkdir', 'type', { len: 1 }], [79, 'type nano', 'type', { len: 0.4 }], [82, 'type up', 'type', { len: 0.6 }], [84.6, 'started', 'bell', { pitch: 'A5', gain: 0.18 }],
  [112.6, 'type backup', 'type', { len: 1.8 }], [118.9, 'type pull', 'type', { len: 1.5 }],
  ...[0, 1, 2, 3, 4, 5, 6].map((i) => [127.6 + i * 0.45, `tick ${i}`, 'blip', { pitch: ['D6', 'E6', 'F#6', 'G6', 'A6', 'B6', 'D7'][i], gain: 0.12 }]),
  [140, 'end card', 'impact', { gain: 0.35 }], [140.8, 'logo', 'bell', { pitch: 'A5', gain: 0.22 }],
  ...transitionHits(SCENES).filter(([b]) => b !== 140),
];

M.film({
  fonts: FONTS, samples: SAMPLES,
  images: { setup: '../shared/shots/setup.png' },
  hits: HITS,
  draw(ctx, u, t, images) { IMG = images; run(ctx, u, SCENES); },
});
