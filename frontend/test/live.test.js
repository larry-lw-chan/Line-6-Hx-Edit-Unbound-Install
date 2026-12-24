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

test('the key is saved in the HX Edit NAM data folder', () => {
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
