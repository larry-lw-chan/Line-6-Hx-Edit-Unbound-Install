'use strict';

// electron-builder's afterPack hook: give the packaged macOS app an ad-hoc signature when no Developer ID is set, so
// the .dmg and .zip hold an app that starts on Apple Silicon (arm64 refuses unsigned code) and passes Gatekeeper's
// "unidentified developer" path on Intel. A real identity (CSC_LINK / CSC_NAME, or mac.identity) is left to
// electron-builder itself.

const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== 'darwin') return;
  if (process.env.CSC_LINK || process.env.CSC_NAME) return;   // electron-builder signs with the player's own identity
  const appName = context.packager.appInfo.productFilename;
  const appPath = path.join(context.appOutDir, `${appName}.app`);
  if (!fs.existsSync(appPath)) return;
  console.log(`  • ad-hoc signing  app=${appPath}`);
  execFileSync('/usr/bin/codesign', ['--force', '--deep', '--sign', '-', appPath], { stdio: 'inherit' });
  execFileSync('/usr/bin/codesign', ['--verify', '--deep', '--strict', appPath], { stdio: 'inherit' });
};
