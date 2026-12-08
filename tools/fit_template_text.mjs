// Lowers the font size of any template text that doesn't fit its box, measured in Chromium with
// the bundled fonts. Run after tools/gen_templates.py (and after `npm run build` in web, which
// writes the font files):   node tools/fit_template_text.mjs [--check]
// With --check it changes nothing and exits 1 if any text overflows (for CI).
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
let chromium;
try { ({ chromium } = require("playwright")); } catch {
  console.error("Needs Playwright: npm install --no-save playwright && npx playwright install chromium"); process.exit(2);
}
const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "server", "signmaster");
const lib = path.join(root, "templates_lib");
const fontsCss = path.join(root, "static", "fonts", "fonts.css");
if (!fs.existsSync(fontsCss)) { console.error(`Missing ${fontsCss}: run npm run build in web first.`); process.exit(2); }
const check = process.argv.includes("--check");
// Fitting leaves 4% headroom so small differences between Chromium builds and font rasterisers
// (CI runners render a few pixels wider than some desktops) never push text over in --check.
const headroom = check ? 1 : 0.96;

const files = fs.readdirSync(lib).filter((f) => f.endsWith(".json")).sort();
const items = [];
for (const f of files) {
  const t = JSON.parse(fs.readFileSync(path.join(lib, f), "utf8"));
  t.document.elements.forEach((e, i) => {
    if (e.type === "text" && e.props?.text && e.style?.fontSize) items.push({ f, i, text: String(e.props.text), w: e.w, h: e.h, s: e.style });
    // Date widgets: size for the longest date they can show (en-AU format, as the player renders it).
    if (e.type === "date" && e.style?.fontSize) items.push({ f, i, text: (e.props?.style === "short") ? "30 Sept 2026" : "Wednesday 30 September 2026", w: e.w, h: e.h, s: e.style });
  });
}

const tmp = fs.mkdtempSync(path.join(fs.realpathSync(process.env.TMPDIR || "/tmp"), "fit-"));
fs.writeFileSync(path.join(tmp, "page.html"), `<html><head><link rel="stylesheet" href="${new URL("file://" + fontsCss)}"></head><body></body></html>`);
const browser = await chromium.launch();
const page = await browser.newPage();
await page.goto("file://" + path.join(tmp, "page.html"));
const results = await page.evaluate(async ({ items, headroom }) => {
  const out = [];
  const families = new Set(items.map((it) => it.s.fontFamily));
  const weights = new Set(items.map((it) => it.s.fontWeight || 400));
  // Load every face used, so measurements use the real fonts rather than fallbacks.
  await Promise.all([...families].flatMap((fam) => [...weights].map((w) => document.fonts.load(`${w} 40px ${fam}`).catch(() => {}))));
  for (const it of items) {
    const s = it.s, d = document.createElement("div");
    Object.assign(d.style, { position: "absolute", left: "0", top: "0", width: it.w * headroom + "px", height: it.h * headroom + "px", boxSizing: "border-box",
      padding: (s.padding || 0) + "px", fontFamily: s.fontFamily, fontWeight: String(s.fontWeight || 400), lineHeight: String(s.lineHeight || 1.2),
      letterSpacing: (s.letterSpacing || 0) + "px", textTransform: s.uppercase ? "uppercase" : "none", fontStyle: s.italic ? "italic" : "normal",
      whiteSpace: "pre-wrap", wordBreak: "break-word" });
    d.textContent = it.text;
    document.body.appendChild(d);
    const fits = (size) => { d.style.fontSize = size + "px"; return d.scrollHeight <= d.clientHeight + 1 && d.scrollWidth <= d.clientWidth + 1; };
    let size = s.fontSize;
    if (!fits(size)) {
      while (size > 12 && !fits(size)) size -= size > 60 ? 2 : 1;
      out.push({ f: it.f, i: it.i, text: it.text, from: s.fontSize, to: size });
    }
    d.remove();
  }
  return out;
}, { items, headroom });
await browser.close();
fs.rmSync(tmp, { recursive: true, force: true });

console.log(`${items.length} text elements in ${files.length} templates; ${results.length} too large for their box.`);
for (const r of results) console.log(`  ${r.f}: "${r.text.slice(0, 40)}" ${r.from}px → ${r.to}px`);
if (check) process.exit(results.length ? 1 : 0);
const byFile = new Map();
for (const r of results) (byFile.get(r.f) || byFile.set(r.f, []).get(r.f)).push(r);
for (const [f, rs] of byFile) {
  const p = path.join(lib, f), t = JSON.parse(fs.readFileSync(p, "utf8"));
  for (const r of rs) t.document.elements[r.i].style.fontSize = r.to;
  fs.writeFileSync(p, JSON.stringify(t, null, 0));
}
if (byFile.size) console.log(`Updated ${byFile.size} files.`);
