// Bundles each test with esbuild (so source modules can use extensionless imports) and runs them.
import { build } from "esbuild";
import { readdirSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { join } from "node:path";
const here = new URL(".", import.meta.url).pathname;
const out = join(here, "..", ".test-dist");
rmSync(out, { recursive: true, force: true });
const files = readdirSync(here).filter((f) => f.endsWith(".test.ts")).map((f) => join(here, f));
await build({ entryPoints: files, outdir: out, bundle: true, platform: "node", format: "esm", outExtension: { ".js": ".mjs" },
  logLevel: "error", external: ["node:*"] });
const r = spawnSync(process.execPath, ["--test", ...readdirSync(out).map((f) => join(out, f))], { stdio: "inherit" });
process.exit(r.status ?? 1);
