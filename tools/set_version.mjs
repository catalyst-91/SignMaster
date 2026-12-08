// Stamps one version into every package, so a release's server, players and installers all report
// the version of its tag (automatic updates compare these). Used by the release workflows:
//   node tools/set_version.mjs 1.2.0        (a leading "v" is dropped)
//   node tools/set_version.mjs --from-ref   (uses GITHUB_REF_NAME when it is a v* tag, else does nothing)
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
let v = process.argv[2];
if (v === "--from-ref") {
  const ref = process.env.GITHUB_REF_NAME || "";
  if (process.env.GITHUB_REF_TYPE !== "tag" || !/^v\d/.test(ref)) { console.log("Not a release tag; versions unchanged."); process.exit(0); }
  v = ref;
}
v = String(v || "").replace(/^v/, "");
if (!/^\d+\.\d+\.\d+([-.][0-9A-Za-z.-]+)?$/.test(v)) { console.error(`Not a version: ${process.argv[2] || ""}`); process.exit(2); }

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
