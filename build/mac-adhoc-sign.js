// electron-builder "afterPack" hook, used for the Mac build only.
//
// Without an Apple Developer certificate electron-builder leaves the app unsigned, and on a Mac with an Apple
// chip a repacked app whose signature no longer matches will not open at all ("WiWiPhotography is damaged"). Signing it
// "ad hoc" (an identity of "-", which needs no certificate) gives a consistent signature, so macOS shows its
// normal "cannot verify the developer" prompt instead, which a person can approve once.
const { execFileSync } = require("node:child_process");
const path = require("node:path");

exports.default = async function adHocSign(context) {
  if (context.electronPlatformName !== "darwin") return; // the Windows build ignores this hook
  const app = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.app`);
  console.log(`  ad-hoc signing ${app} (no Apple developer certificate)`);
  execFileSync("codesign", ["--force", "--deep", "--sign", "-", app], { stdio: "inherit" });
  // fail the build here, not on someone's Mac
  execFileSync("codesign", ["--verify", "--deep", "--strict", app], { stdio: "inherit" });
};
