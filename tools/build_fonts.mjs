// Copies the bundled open-licence fonts (SIL OFL / Apache, via @fontsource) into the server's static
// folder as /player/fonts/: fonts.css (@font-face rules), fonts.json (catalogue for the Studio) and
// the woff2 files (Latin subset, up to three weights per family). Players and the Studio load the same
// files, so a design looks identical on screen and in the editor, and works offline.
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const src = join(root, "web", "node_modules", "@fontsource");
const out = join(root, "server", "signmaster", "static", "fonts");
if (!existsSync(src)) { console.error("web/node_modules/@fontsource missing: run npm ci in web/"); process.exit(1); }
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

const fallback = { "sans-serif": "Arial, sans-serif", serif: "Georgia, serif", display: "Impact, Arial, sans-serif",
  handwriting: "'Comic Sans MS', cursive", monospace: "Consolas, monospace" };
const pick = (ws) => {
  const want = [400, 700, 900].filter((w) => ws.includes(w));
  if (!want.length) return [ws.includes(400) ? 400 : ws[0]];
  if (!want.includes(900) && ws.some((w) => w > 700)) want.push(Math.max(...ws));
  return want;
};
const css = [];
const catalog = [];
for (const id of readdirSync(src).sort()) {
  const metaPath = join(src, id, "metadata.json");
  if (!existsSync(metaPath)) continue;
  const meta = JSON.parse(readFileSync(metaPath, "utf8"));
  const weights = pick(meta.weights || [400]);
  const got = [];
  for (const w of weights) {
    const file = `${id}-latin-${w}-normal.woff2`;
    const from = join(src, id, "files", file);
    if (!existsSync(from)) continue;
    copyFileSync(from, join(out, file));
    css.push(`@font-face{font-family:'${meta.family}';font-style:normal;font-weight:${w};font-display:swap;src:url(${file}) format('woff2')}`);
    got.push(w);
  }
  if (!got.length) continue;
  catalog.push({ id, family: meta.family, category: meta.category, weights: got,
    stack: `'${meta.family}', ${fallback[meta.category] || "sans-serif"}`, license: (meta.license && meta.license.type) || "OFL-1.1" });
}
writeFileSync(join(out, "fonts.css"), css.join("\n") + "\n");
writeFileSync(join(out, "fonts.json"), JSON.stringify(catalog, null, 1));
console.log(`fonts: ${catalog.length} families, ${css.length} files -> ${out}`);
