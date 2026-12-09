// Captures real SIGNMASTER screens for the training videos from a fresh demo server.
//   node training-videos/capture.mjs      (from the repository root)
// Writes training-videos/shared/shots/*.png  (desktop 1440x900 @2x, phone 430x932 @2x, screens 1920x1080 @1x)
import { spawn } from "node:child_process";
import { mkdtempSync, mkdirSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createRequire } from "node:module";
import zlib from "node:zlib";

const { chromium } = createRequire(import.meta.url)("playwright");
const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const out = join(here, "shared", "shots");
mkdirSync(out, { recursive: true });
const PORT = 8771, BASE = `http://localhost:${PORT}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-train-"));
const ADMIN = { user: "admin", pass: "Tra1ningVideoPass" };

const server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
  cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
    SIGNMASTER_DISCOVERY_ENABLED: "false", SIGNMASTER_UPDATE_CHECK: "false" }, stdio: "inherit" });
const stop = () => new Promise((r) => { server.once("exit", r); server.kill("SIGTERM"); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function png(w, h, rgb) { // solid-colour PNG for a media upload
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const o = y * (w * 3 + 1) + 1 + x * 3; raw[o] = rgb[0]; raw[o + 1] = rgb[1]; raw[o + 2] = rgb[2]; }
  const crc = (b) => { let c, t = []; for (let n = 0; n < 256; n++) { c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } let x = 0xffffffff; for (const v of b) x = t[(x ^ v) & 0xff] ^ (x >>> 8); return (x ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => { const l = Buffer.alloc(4); l.writeUInt32BE(data.length); const td = Buffer.concat([Buffer.from(type), data]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([l, td, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk("IHDR", ihdr), chunk("IDAT", zlib.deflateSync(raw)), chunk("IEND", Buffer.alloc(0))]);
}

try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(BASE + "/healthz")).ok) break; } catch {}
    if (i > 80) throw new Error("server did not start");
    await wait(250);
  }
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark" });
  const dash = await ctx.newPage();
  const boxes = {};
  const mark = async (name, key, loc, page = dash) => {
    try {
      const b = await loc.first().boundingBox({ timeout: 3000 }); const vp = page.viewportSize();
      (boxes[name] ??= {})[key] = [b.x / vp.width, b.y / vp.height, b.width / vp.width, b.height / vp.height].map((v) => +v.toFixed(4));
    } catch (e) { console.log(`  (no box ${name}.${key})`); }
  };
  const shot = async (name, page = dash) => { await wait(900); await page.screenshot({ path: join(out, name + ".png") }); console.log(name); };

  // First-run setup, filled in.
  await dash.goto(BASE + "/");
  await dash.getByLabel("Server name").fill("Riverside Group");
  await dash.getByLabel("Username").fill(ADMIN.user);
  await dash.locator("input[type=password]").first().fill(ADMIN.pass);
  await dash.getByLabel("Confirm password").fill(ADMIN.pass);
  await mark("setup", "form", dash.locator("form").first());
  await mark("setup", "create", dash.getByRole("button", { name: "Create administrator" }));
  await shot("setup");
  await dash.getByRole("button", { name: "Create administrator" }).click();
  await dash.getByRole("button", { name: "Sign out" }).waitFor({ timeout: 15000 });

  // A screen with no server yet: the player's own setup screen, address typed in.
  const scr = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  const setupPage = await scr.newPage();
  await setupPage.goto(pathToFileURL(join(root, "server/signmaster/static/player/index.html")).href);
  await setupPage.locator(".sm-input").waitFor();
  await setupPage.locator(".sm-input").fill("https://signage.example.com");
  await mark("player-setup", "input", setupPage.locator(".sm-input"), setupPage);
  await mark("player-setup", "connect", setupPage.getByText("Connect"), setupPage);
  await mark("player-setup", "card", setupPage.locator(".sm-card"), setupPage);
  await shot("player-setup", setupPage);
  await scr.close();

  // Three screens at different places show pairing codes; pair them.
  const names = ["Lobby screen", "Café menu board", "Warehouse noticeboard"];
  const screens = [];
  for (let i = 0; i < names.length; i++) {
    const c = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    const p = await c.newPage();
    await p.goto(BASE + "/player/");
    const code = (await p.locator(".sm-code").textContent({ timeout: 15000 })).replace(/\s/g, "");
    if (i === 0) { await mark("player-code", "code", p.locator(".sm-code"), p); await mark("player-code", "card", p.locator(".sm-card"), p); await shot("player-code", p); }
    await dash.goto(BASE + "/players");
    await dash.getByRole("button", { name: "Pair a player" }).first().click();
    await dash.getByLabel("Pairing code").fill(code);
    await dash.getByLabel("Player name").fill(names[i]);
    if (i === 0) {
      await mark("pair-modal", "modal", dash.locator(".modal"));
      await mark("pair-modal", "code", dash.getByLabel("Pairing code"));
      await mark("pair-modal", "name", dash.getByLabel("Player name"));
      await mark("pair-modal", "site", dash.locator(".modal label.field", { hasText: "Site" }));
      await mark("pair-modal", "pair", dash.getByRole("button", { name: "Pair player" }));
      await shot("pair-modal");
    }
    await dash.getByRole("button", { name: "Pair player" }).click();
    await dash.getByText(names[i]).first().waitFor({ timeout: 10000 });
    await p.locator(".sm-code").waitFor({ state: "detached", timeout: 20000 });
    screens.push(p);
  }
  await wait(2500);
  await dash.goto(BASE + "/players");
  await mark("players", "table", dash.locator("table").first());
  await mark("players", "pair", dash.getByRole("button", { name: "Pair a player" }));
  await shot("players");
  await screens[0].bringToFront?.();
  await shot("player-paired", screens[0]);

  // Dashboard home and monitoring wall.
  await dash.goto(BASE + "/");
  await mark("dashboard", "stats", dash.getByText("Players online").locator("xpath=.."));
  await mark("dashboard", "players", dash.locator(".card, section", { hasText: "Open wall" }));
  await shot("dashboard");
  await dash.goto(BASE + "/monitoring");
  await shot("monitoring");
  await dash.goto(BASE + "/sites");
  await shot("sites");

  // Media library with an upload.
  await dash.goto(BASE + "/media");
  await dash.locator("input[type=file]").first().setInputFiles({ name: "autumn-specials.png", mimeType: "image/png", buffer: png(1600, 900, [46, 120, 110]) });
  await dash.getByText("autumn-specials.png").first().waitFor({ timeout: 20000 });
  await mark("media", "drop", dash.getByText("Drop images", { exact: false }));
  await mark("media", "tile", dash.getByText("autumn-specials", { exact: true }).locator("xpath=../.."));
  await mark("media", "upload", dash.getByRole("button", { name: "Upload files" }));
  await shot("media");

  // Studio: templates, then a menu layout from a template, then preview.
  await dash.goto(BASE + "/studio");
  await dash.getByRole("tab", { name: "Templates" }).click();
  await dash.locator(".tpl-card").first().waitFor();
  await wait(1500);
  await mark("templates", "purpose", dash.getByText("What is the screen for?").locator("xpath=.."));
  await mark("templates", "grid", dash.locator(".tpl-card").first());
  await shot("templates");
  await dash.getByLabel("Search templates").fill("Classic menu board, Chalkboard");
  const card = dash.locator(".tpl-card", { hasText: "Classic menu board, Chalkboard" }).first();
  await card.click();
  await dash.getByLabel("Name").fill("Café menu");
  await mark("template-create", "modal", dash.locator(".modal"));
  await mark("template-create", "create", dash.getByRole("button", { name: "Create and open" }));
  await shot("template-create");
  await dash.getByRole("button", { name: "Create and open" }).click();
  await dash.waitForURL(/\/studio\/\d+/, { timeout: 10000 });
  await dash.getByText("Today's menu").first().waitFor({ timeout: 10000 });
  await wait(1500);
  await mark("studio-editor", "canvas", dash.getByText("Today's menu").first().locator("xpath=ancestor::*[contains(@class,'stage') or contains(@class,'canvas')][1]"));
  await mark("studio-editor", "elements", dash.getByRole("tab", { name: "Elements" }).or(dash.getByText("Elements", { exact: true })));
  await mark("studio-editor", "preview", dash.getByRole("button", { name: "Preview", exact: true }));
  await mark("studio-editor", "timeline", dash.getByText("Timeline", { exact: true }));
  await shot("studio-editor");

  // Playlists page.
  await dash.goto(BASE + "/playlists");
  await mark("playlists", "new", dash.getByRole("button", { name: "New playlist" }));
  await shot("playlists");

  // Schedule: new schedule for the café screen.
  await dash.goto(BASE + "/schedule");
  await dash.getByRole("button", { name: "New schedule" }).first().click();
  await dash.getByLabel("Name").fill("Menu all day");
  const field = (label) => dash.locator(".modal label.field").filter({ has: dash.locator(":scope > span", { hasText: new RegExp(`^${label}$`) }) });
  await field("What to show").locator("select").selectOption("layout");
  await field("Layout").locator("select").selectOption({ label: "Café menu" });
  await dash.locator("label.check", { hasText: "Café menu board" }).locator("input").check();
  await mark("schedule-modal", "modal", dash.locator(".modal"));
  await mark("schedule-modal", "name", field("Name"));
  await mark("schedule-modal", "what", field("What to show"));
  await mark("schedule-modal", "layout", field("Layout"));
  await mark("schedule-modal", "players", dash.locator("label.check", { hasText: "Café menu board" }).locator("xpath=.."));
  await mark("schedule-modal", "days", dash.locator(".modal").getByText("Days", { exact: true }).locator("xpath=.."));
  await mark("schedule-modal", "create", dash.getByRole("button", { name: "Create schedule" }));
  await shot("schedule-modal");
  await dash.getByRole("button", { name: "Create schedule" }).click();
  await wait(1500);
  await mark("schedule", "bar", dash.getByText("Menu all day").first());
  await mark("schedule", "grid", dash.getByText("Café menu board").first().locator("xpath=ancestor::*[contains(@class,'card') or contains(@class,'lanes') or contains(@class,'week')][1]"));
  await shot("schedule");

  // The café screen now shows the menu.
  await screens[1].getByText("Today's menu").first().waitFor({ timeout: 45000 });
  await wait(2500);
  await shot("player-menu", screens[1]);

  // Deployments, emergency, enrolment keys, updates, backups.
  await dash.goto(BASE + "/monitoring");
  await dash.getByRole("button", { name: "Refresh screenshots" }).click().catch(() => {});
  await wait(6000);
  await dash.goto(BASE + "/monitoring");
  await wait(2000);
  await shot("monitoring");
  await dash.goto(BASE + "/deployments");
  await mark("deployments", "table", dash.locator("table").first());
  await mark("deployments", "rollback", dash.getByText("Roll back to this").first());
  await shot("deployments");
  await dash.goto(BASE + "/emergency");
  await mark("emergency", "presets", dash.getByText("Start from a preset").locator("xpath=.."));
  await mark("emergency", "new", dash.getByRole("button", { name: "New emergency message" }));
  await shot("emergency");
  await dash.goto(BASE + "/integrations");
  await dash.getByRole("tab", { name: "Bulk provisioning" }).click();
  await mark("provisioning", "create", dash.getByRole("button", { name: "Create enrolment key" }));
  await mark("provisioning", "tab", dash.getByRole("tab", { name: "Bulk provisioning" }));
  await shot("provisioning");
  await dash.getByRole("button", { name: "Create enrolment key" }).click();
  await dash.locator(".modal").getByLabel("Name").first().fill("Brisbane store rollout");
  await mark("enrolment-modal", "modal", dash.locator(".modal"));
  await shot("enrolment-modal");
  await dash.keyboard.press("Escape");
  await dash.goto(BASE + "/system");
  await dash.getByRole("tab", { name: "Updates" }).click();
  await dash.getByRole("heading", { name: "Automatic updates" }).waitFor();
  await mark("updates", "auto", dash.getByRole("heading", { name: "Automatic updates" }).locator("xpath=.."));
  await shot("updates");
  // The automatic-updates panel on its own (the server panel beside it shows a demo-only warning).
  await dash.screenshot({ path: join(out, "updates-auto.png"), clip: { x: 847, y: 229.5, width: 547, height: 535.5 } });
  await dash.getByRole("tab", { name: "Backup and restore" }).click();
  await shot("backups");

  // Phone-width versions of key pages for the vertical cuts.
  const phone = await (await browser.newContext({ viewport: { width: 430, height: 932 }, deviceScaleFactor: 2, colorScheme: "dark", storageState: await ctx.storageState() })).newPage();
  for (const [name, path] of [["m-dashboard", "/"], ["m-players", "/players"], ["m-schedule", "/schedule"], ["m-templates", "/studio"]]) {
    await phone.goto(BASE + path);
    if (name === "m-templates") { await phone.getByRole("tab", { name: "Templates" }).click(); await phone.locator(".tpl-card").first().waitFor(); await wait(1200); }
    await shot(name, phone);
  }
  writeFileSync(join(out, "boxes.json"), JSON.stringify(boxes, null, 1));
  await browser.close();
} finally {
  await stop();
}
