// Packages the HTML5 player for a signage OS: copies player/dist and the font library, adds the
// platform's signmaster-bridge.js and its manifest, and zips it where no vendor tool is needed.
//   node platforms/package.mjs tizen|webos|brightsign|android [--server https://host:8080] [--key sme_...]
// Output: platforms/<target>/build/ (and a .zip/.wgt where noted). Vendor signing is a separate step.
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const [target, ...rest] = process.argv.slice(2);
const opt = (k) => { const i = rest.indexOf(k); return i >= 0 ? rest[i + 1] : undefined; };
const TARGETS = {
  tizen: { manifest: ["config.xml"], dest: "build", zip: "signmaster-player.wgt" },
  webos: { manifest: ["appinfo.json", "icon.png"], dest: "build", zip: "signmaster-webos-app.zip" },
  brightsign: { manifest: ["autorun.brs"], dest: "build", zip: "signmaster-brightsign.zip", sub: "player" },
  android: { manifest: [], dest: "app/src/main/assets/player", zip: null },
};
const t = TARGETS[target];
if (!t) { console.error("usage: node platforms/package.mjs tizen|webos|brightsign|android [--server URL] [--key KEY]"); process.exit(2); }
const dist = join(root, "player", "dist");
if (!existsSync(join(dist, "index.html"))) { console.error("Build the player first: cd player && npm ci && npm run build"); process.exit(1); }

const out = join(here, target, t.dest);
rmSync(out, { recursive: true, force: true });
const playerDir = t.sub ? join(out, t.sub) : out;
mkdirSync(playerDir, { recursive: true });
cpSync(dist, playerDir, { recursive: true });
// file:// packages can't run service workers; Android serves assets from a secure https origin, so it keeps sw.js.
if (target !== "android") rmSync(join(playerDir, "sw.js"), { force: true });
const fonts = join(root, "server", "signmaster", "static", "fonts");
if (existsSync(fonts)) cpSync(fonts, join(playerDir, "fonts"), { recursive: true });
for (const f of t.manifest) if (existsSync(join(here, target, f))) cpSync(join(here, target, f), join(out, f));

// Optional provisioning baked into the package: the bridge reads signmaster-config.json.
const cfg = {};
if (opt("--server")) cfg.server = opt("--server");
if (opt("--key")) cfg.enrollment_key = opt("--key");
// Provisioning is embedded at the top of the bridge so it loads without file:// XHR.
const bridge = readFileSync(join(here, target, "signmaster-bridge.js"), "utf8");
writeFileSync(join(playerDir, "signmaster-bridge.js"), `window.SIGNMASTER_CONFIG = ${JSON.stringify(cfg)};\n${bridge}`);

if (t.zip) {
  const zip = join(here, target, t.zip);
  rmSync(zip, { force: true });
  try { execFileSync("zip", ["-qr", zip, "."], { cwd: out }); console.log("wrote", zip); }
  catch { console.log("zip not found: package the contents of", out, "yourself"); }
}
console.log(`${target} package in ${out}`);
if (target === "tizen") console.log("Sign the .wgt with your Samsung certificate (Tizen Studio) before installing; see docs/install/samsung-tizen.md");
if (target === "webos") console.log("Create the .ipk with: ares-package platforms/webos/build ; see docs/install/lg-webos.md");
