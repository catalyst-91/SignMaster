// Retakes the README screenshots that depend on templates and recent features, at 2x, from a fresh
// demo server. Run after building web and player:   NODE_PATH=$(npm root -g) node tools/screenshots.mjs
// Writes docs/screenshots/{templates,output-menu,updates}.png
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const { chromium } = createRequire(import.meta.url)("playwright");
const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "docs", "screenshots");
const PORT = 8767, BASE = `http://localhost:${PORT}`;
const dataDir = mkdtempSync(join(tmpdir(), "sm-shots-"));
const ADMIN = { username: "admin", password: "Screensh0tPassword" };

const server = spawn(join(root, ".venv/bin/python"), ["-m", "signmaster", "run", "--port", String(PORT), "--log-level", "warning"], {
  cwd: join(root, "server"), env: { ...process.env, SIGNMASTER_DATA_DIR: dataDir, SIGNMASTER_AUTO_BACKUP_HOURS: "0",
    SIGNMASTER_DISCOVERY_ENABLED: "false" }, stdio: "inherit" });
const stop = () => new Promise((r) => { server.once("exit", r); server.kill("SIGTERM"); });

try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(BASE + "/healthz")).ok) break; } catch {}
    if (i > 80) throw new Error("server did not start");
    await new Promise((r) => setTimeout(r, 250));
  }
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark" });
  const r = await page.request.post(BASE + "/api/v1/auth/setup", { data: { ...ADMIN, server_name: "Riverside Café", site_name: "Riverside" } });
  if (!r.ok()) throw new Error(await r.text());

  // Template gallery with a purpose chosen, so recommendations show.
  await page.goto(BASE + "/studio");
  await page.getByRole("tab", { name: "Templates" }).click();
  await page.locator(".tpl-card").first().waitFor();
  await page.waitForTimeout(1500); // thumbnails and fonts
  await page.screenshot({ path: join(out, "templates.png") });
  console.log("templates.png");

  // A portrait menu as a screen shows it (Studio preview).
  await page.getByLabel("Search templates").fill("Café Menu (Portrait)");
  await page.locator(".tpl-card", { hasText: "Café Menu (Portrait)" }).first().click();
  await page.getByLabel("Name").fill("Café menu");
  await page.getByRole("button", { name: "Create and open" }).click();
  await page.waitForURL(/\/studio\/\d+/);
  await page.getByRole("button", { name: "Preview", exact: true }).click();
  await page.locator(".preview-stage").waitFor();
  await page.waitForTimeout(2500); // entrance animations
  await page.screenshot({ path: join(out, "output-menu.png") });
  console.log("output-menu.png");
  await page.keyboard.press("Escape");

  // System → Updates.
  await page.goto(BASE + "/system");
  await page.getByRole("tab", { name: "Updates" }).or(page.getByRole("button", { name: "Updates", exact: true })).first().click();
  await page.getByRole("heading", { name: "Automatic updates" }).waitFor();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: join(out, "updates.png") });
  console.log("updates.png");
  await browser.close();
} finally {
  await stop();
}
