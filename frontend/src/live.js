'use strict';

// The live HX Edit NAM session (backend/src/start-hx-edit-nam-macos.py: HX Edit 3.82 on Apple Silicon with a Frida
// Gadget injected into it) and the saved TONE3000 Publishable Key. Free of Electron imports so node --test can check it.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');

// tone_preview.publishable_key: only a Publishable Key, never a secret one.
const KEY_PREFIX = 't3k_pub_';

/** The saved key's file (the same path tone_preview.KEY_FILE reads: ~/Library/Application Support/HX Edit NAM on macOS). */
function keyFile({ platform = process.platform, home = os.homedir(), env = process.env } = {}) {
  const base = platform === 'darwin'
    ? path.join(home, 'Library', 'Application Support')
    : (env.LOCALAPPDATA || home);
  return path.join(base, 'HX Edit NAM', 'tone3000-publishable-key');
}

function validKey(value) {
  return typeof value === 'string' && value.startsWith(KEY_PREFIX) && !/\s/.test(value);
}

function readKey(options) {
  try {
    return fs.readFileSync(keyFile(options), 'utf8').trim();
  } catch (error) {
    return '';
  }
}

function keySaved(options) {
  return validKey(readKey(options));
}

function writeKey(value, options) {
  if (!validKey(value)) return false;
  const file = keyFile(options);
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  fs.writeFileSync(file, value, { encoding: 'utf8', mode: 0o600 });
  return true;
}

function removeKey(options) {
  try {
    fs.unlinkSync(keyFile(options));
    return true;
  } catch (error) {
    return false;
  }
}

/**
 * Whether the live HX Edit NAM session can start here: an Apple Silicon Mac (start-hx-edit-nam-macos.py injects a
 * Frida Gadget into HX Edit's arm64 executable) with the pieces frontend/scripts/bundle-backend.py puts beside it.
 */
function support({ platform = process.platform, arch = process.arch, srcDir }) {
  if (platform !== 'darwin') {
    return { supported: false, reason: 'The live HX Edit NAM session runs on macOS only. The Workbench works anywhere.' };
  }
  if (arch !== 'arm64') {
    return { supported: false, reason: 'The live HX Edit NAM session needs an Apple Silicon Mac (arm64). The Workbench works on Intel Macs too.' };
  }
  const script = path.join(srcDir, 'start-hx-edit-nam-macos.py');
  if (!fs.existsSync(script)) {
    return { supported: false, reason: `The live launcher is missing from the app's backend (${script}).` };
  }
  for (const name of ['gadget.dylib', 'tone-browser-macos.dylib']) {
    if (!fs.existsSync(path.join(srcDir, name))) {
      return {
        supported: false,
        reason: `The live session's ${name} is missing. Build the app's backend with frontend/scripts/bundle-backend.py on an Apple Silicon Mac.`,
      };
    }
  }
  return { supported: true, script };
}

/** Start the live session: {child, output} — output() is the last lines it printed (for an error dialog). */
function launch({ python, script, cwd, env = {} }) {
  const child = spawn(python, ['-E', '-s', '-B', '-u', script], {
    cwd,
    env: { ...process.env, ...env },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  const lines = [];
  const keep = chunk => {
    for (const line of chunk.toString('utf8').split(/\r?\n/)) {
      if (!line) continue;
      lines.push(line);
      if (lines.length > 40) lines.shift();
    }
  };
  child.stdout.on('data', keep);
  child.stderr.on('data', keep);
  return { child, output: () => lines.slice() };
}

module.exports = { KEY_PREFIX, keyFile, keySaved, launch, readKey, removeKey, support, validKey, writeKey };
