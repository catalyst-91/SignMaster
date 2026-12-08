// Builds the player into dist/ and copies it into the server's static folder.
import { build } from "esbuild";
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const dist = join(here, "dist");
const pkg = JSON.parse(readFileSync(join(here, "package.json"), "utf8"));
rmSync(dist, { recursive: true, force: true });
mkdirSync(dist, { recursive: true });

const common = { bundle: true, minify: true, sourcemap: false, target: ["chrome56", "safari11"], logLevel: "info",
  define: { __PLAYER_VERSION__: JSON.stringify(pkg.version) } };
await build({ ...common, entryPoints: [join(here, "src/main.ts")], outfile: join(dist, "player.js"), format: "iife" });
await build({ ...common, entryPoints: [join(here, "src/sw.ts")], outfile: join(dist, "sw.js"), format: "iife" });
cpSync(join(here, "src/index.html"), join(dist, "index.html"));
writeFileSync(join(dist, "player.css"), readFileSync(join(here, "src/renderer.css"), "utf8") + "\n" + readFileSync(join(here, "src/player.css"), "utf8"));
writeFileSync(join(dist, "version.json"), JSON.stringify({ version: pkg.version, built: new Date().toISOString() }));

const serverStatic = join(here, "..", "server", "signmaster", "static", "player");
if (existsSync(join(here, "..", "server"))) {
  rmSync(serverStatic, { recursive: true, force: true });
  mkdirSync(serverStatic, { recursive: true });
  cpSync(dist, serverStatic, { recursive: true });
  console.log("copied to", serverStatic);
}
