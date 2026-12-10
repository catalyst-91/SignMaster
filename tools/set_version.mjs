// Stamps one version into every package, so a release's server, players and installers all report
// the version of its tag (automatic updates compare these). Used by the release workflows:
//   node tools/set_version.mjs 1.2.0        (a leading "v" is dropped)
//   node tools/set_version.mjs --from-ref   (uses GITHUB_REF_NAME when it is a v* tag, else does nothing)
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
/** "v1.2.0", "V1.2.0", "v.1.2.0", "v 1.2.0" and "1.2.0" all mean 1.2.0. Returns null if it isn't a version. */
export function normalise(tag) {
  const v = String(tag || "").trim().replace(/^[vV][.\s_-]*/, "");
  return /^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$/.test(v) ? v : null;
}

let v = process.argv[2];
if (v === "--check") {
  const cases = { "v1.2.0": "1.2.0", "V1.2.0": "1.2.0", "v.1.1.1": "1.1.1", "1.3.0": "1.3.0", "v2.0.0-beta.1": "2.0.0-beta.1", "v1.2": null, "vNext": null };
  for (const [k, want] of Object.entries(cases)) if (normalise(k) !== want) { console.error(`normalise(${k}) = ${normalise(k)}, wanted ${want}`); process.exit(1); }
  console.log("Tag forms OK");
  process.exit(0);
}
if (v === "--from-ref") {
  const ref = process.env.GITHUB_REF_NAME || "";
  if (process.env.GITHUB_REF_TYPE !== "tag" || !/^[vV]/.test(ref)) { console.log("Not a release tag; versions unchanged."); process.exit(0); }
  // A release tag that isn't a version would otherwise build downloads that report the wrong
  // version (and never update). Stop the release with a clear message instead.
  if (!normalise(ref)) { console.error(`The tag "${ref}" isn't a version. Delete the release and tag it like v1.2.0.`); process.exit(2); }
  v = ref;
}
v = normalise(v);
if (!v) { console.error(`Not a version: ${process.argv[2] || ""}`); process.exit(2); }

const edits = [
  ["server/signmaster/__init__.py", /__version__ = "[^"]*"/, `__version__ = "${v}"`],
  ["server/pyproject.toml", /^version = "[^"]*"/m, `version = "${v}"`],
  ["packaging/windows/installer.iss", /#define AppVersion "[^"]*"/, `#define AppVersion "${v}"`],
  ["platforms/tizen/config.xml", /(<widget [^>]*?\bversion=")[^"]*"/, `$1${v.split(/[-+]/)[0]}"`],
];
for (const [file, re, rep] of edits) {
  const p = join(root, file), s = readFileSync(p, "utf8");
  if (!re.test(s)) { console.error(`No version found in ${file}`); process.exit(1); }
  writeFileSync(p, s.replace(re, rep));
}
for (const file of ["player/package.json", "web/package.json", "platforms/electron/package.json", "platforms/webos/appinfo.json"]) {
  const p = join(root, file), j = JSON.parse(readFileSync(p, "utf8"));
  j.version = file.includes("webos") ? v.split(/[-+]/)[0] : v;
  writeFileSync(p, JSON.stringify(j, null, 2) + "\n");
}
console.log(`Version set to ${v}`);
