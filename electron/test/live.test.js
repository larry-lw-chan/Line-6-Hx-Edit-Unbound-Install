'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const live = require('../src/live');

function tempDir(prefix) {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

test('only a Publishable Key (t3k_pub_, no spaces) is accepted', () => {
  assert.equal(live.validKey('t3k_pub_abc123'), true);
  assert.equal(live.validKey('t3k_sec_abc123'), false);
  assert.equal(live.validKey('t3k_pub_abc 123'), false);
  assert.equal(live.validKey(''), false);
  assert.equal(live.validKey(null), false);
});

test('the key is saved where tone_preview.KEY_FILE reads it', () => {
  const home = tempDir('hx-live-');
  const options = { platform: 'darwin', home, env: {} };
  assert.equal(live.keyFile(options), path.join(home, 'Library', 'Application Support', 'HX Edit NAM', 'tone3000-publishable-key'));
  assert.equal(live.keySaved(options), false);
  assert.equal(live.writeKey('t3k_sec_nope', options), false);
  assert.equal(live.writeKey('t3k_pub_demo', options), true);
  assert.equal(live.keySaved(options), true);
  assert.equal(live.readKey(options), 't3k_pub_demo');
  assert.equal(live.removeKey(options), true);
  assert.equal(live.keySaved(options), false);
});

test('the live session is Apple Silicon macOS only', () => {
  const src = tempDir('hx-live-src-');
  const other = live.support({ platform: 'win32', arch: 'x64', srcDir: src });
  assert.equal(other.supported, false);
  assert.match(other.reason, /macOS only/);
  const intel = live.support({ platform: 'darwin', arch: 'x64', srcDir: src });
  assert.equal(intel.supported, false);
  assert.match(intel.reason, /Apple Silicon/);
});

test('support needs the launcher, the Frida Gadget and the TONE3000 pane beside it', () => {
  const src = tempDir('hx-live-src-');
  fs.writeFileSync(path.join(src, 'start-hx-edit-nam-macos.py'), '');
  let found = live.support({ platform: 'darwin', arch: 'arm64', srcDir: src });
  assert.equal(found.supported, false);
  assert.match(found.reason, /gadget\.dylib/);
  fs.writeFileSync(path.join(src, 'gadget.dylib'), '');
  fs.writeFileSync(path.join(src, 'tone-browser-macos.dylib'), '');
  found = live.support({ platform: 'darwin', arch: 'arm64', srcDir: src });
  assert.equal(found.supported, true);
  assert.equal(found.script, path.join(src, 'start-hx-edit-nam-macos.py'));
});
