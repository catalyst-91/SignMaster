# Training videos

Seven short training videos, each rendered in 16:9 and 9:16, with captions and synthesized music (no voice):

| Folder | Video | Length |
| --- | --- | --- |
| `how-it-works/` | How SIGNMASTER works | 60 s |
| `cloud-setup/` | Set up the cloud server (Oracle Cloud and others) | 90 s |
| `pair-players/` | Connect and pair a player | 60 s |
| `publish-content/` | Create and publish content | 90 s |
| `venues-screens/` | What's new 1: venues and screen setup | 75 s |
| `engage-people/` | What's new 2: engage people at the screen | 75 s |
| `run-safely/` | What's new 3: run it safely | 75 s |

Every screen in them is a real screenshot of SIGNMASTER, captured from a demo server by `capture.mjs`.
Each film is a canvas animation that is a pure function of time (`<film>/film.js`, built on
`shared/kit.js` and `shared/motion.js`); its plan is in `<film>/docs/shotlist.md` and its beat grid
in `<film>/beats.json`.

## Re-making them after the app changes

Rendering uses the *motion-reel* skill's scripts (render, sound effects, mix). You need Node 20+,
Playwright with Chromium, ffmpeg and uv.

1. Build the dashboard and player, and set up the server's `.venv`, as for development.
2. Capture fresh screenshots (and element positions) from a temporary demo server:

   ```bash
   node training-videos/capture.mjs
   ```

   For the three "what's new" films, also run `node training-videos/capture-new.mjs`, which seeds a demo
   server with venues, queues, polls, alerts and so on and writes `shared/shots/n-*.png` (the
   highlight boxes for those films are set by hand in each `film.js`). `n-setup-panel-turned.png` is
   `n-setup-panel.png` turned 180 degrees, as the upside-down TV in that shot is seen in the room.

   This writes `shared/shots/*.png` and `shared/shots/boxes.json`. If highlight boxes moved, update
   `shared/boxes.js` from `boxes.json` (a few boxes are set by hand there, marked by where they differ).
3. Make the music beds once (they are seeded, so they come out the same):

   ```bash
   cd training-videos
   S=/path/to/motion-reel   # the skill folder
   uv run $S/scripts/beats.py how-it-works --synth --bpm 96 --flavor lofi --tonic D --mode major --drop 2 --seed 1
   uv run $S/scripts/beats.py cloud-setup --synth --bpm 96 --flavor lofi --tonic A --mode dorian --drop 2 --seed 2
   uv run $S/scripts/beats.py pair-players --synth --bpm 96 --flavor lofi --tonic F --mode major --drop 2 --seed 3
   uv run $S/scripts/beats.py publish-content --synth --bpm 96 --flavor lofi --tonic G --mode mixolydian --drop 2 --seed 4
   uv run $S/scripts/beats.py venues-screens --synth --bpm 96 --flavor lofi --tonic C --mode major --drop 2 --seed 5 --duration 75
   uv run $S/scripts/beats.py engage-people --synth --bpm 96 --flavor lofi --tonic E --mode dorian --drop 2 --seed 6 --duration 75
   uv run $S/scripts/beats.py run-safely --synth --bpm 96 --flavor lofi --tonic Bb --mode major --drop 2 --seed 7 --duration 75
   ```

4. Make the sound effects for each film (`node $S/scripts/sfx.mjs <film>`), then render everything
   (about an hour on 4 cores; `FILMS="venues-screens"` renders just the ones named):

   ```bash
   MOTION_REEL=$S ./render_all.sh
   ```

   Finished files: `out/<film>/final.mp4` (16:9) and `out/<film>/final_9x16.mp4`. The 16:9 versions
   are published in `docs/videos/` and linked from the main README; copy new renders there.

To preview a film while editing, serve this folder (for example `npx serve training-videos`) and
open `/<film>/index.html`; add `?format=9x16` for the vertical cut.
