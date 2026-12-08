// Copies the built HTML5 player (and the font library) into app/ for packaging.
import { cpSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const player = join(here, "..", "..", "player", "dist");
const fonts = join(here, "..", "..", "server", "signmaster", "static", "fonts");
if (!existsSync(join(player, "index.html"))) {
  console.error("Build the player first: cd player && npm ci && npm run build");
  process.exit(1);
}
const out = join(here, "app");
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
cpSync(player, out, { recursive: true });
if (existsSync(fonts)) cpSync(fonts, join(out, "fonts"), { recursive: true });
console.log("player bundled into", out);
