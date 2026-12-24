'use strict';

// The saved TONE3000 Publishable Key. Free of Electron imports so node --test can check it.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

// Only a Publishable Key, never a Secret Key.
const KEY_PREFIX = 't3k_pub_';

/** The saved key's file (~/Library/Application Support/HX Edit NAM on macOS). */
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

module.exports = { KEY_PREFIX, keyFile, keySaved, readKey, removeKey, validKey, writeKey };
