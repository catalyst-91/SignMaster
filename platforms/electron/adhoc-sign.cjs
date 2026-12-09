// electron-builder afterPack hook (macOS only). Without a Developer ID certificate the app still has to be
// signed for Apple silicon Macs to open it, so it gets an ad-hoc signature here, before the .dmg and .zip
// are made. With a certificate, electron-builder signs it properly afterwards and replaces this signature.
const { execFileSync } = require("node:child_process");
const path = require("node:path");

exports.default = async function adhocSign(ctx) {
  if (ctx.electronPlatformName !== "darwin" || process.env.CSC_LINK) return;
  const app = path.join(ctx.appOutDir, `${ctx.packager.appInfo.productFilename}.app`);
  execFileSync("codesign", ["--force", "--deep", "--sign", "-", app], { stdio: "inherit" });
  console.log(`  • ad-hoc signed ${app}`);
};
