'use strict';

// The real thing: workbench_demo.py --electron started the way the app starts it, then spoken to over HTTP. Skipped
// when this machine has no Python with msgpack and Pillow, or no HX Edit 3.82 resources to build the catalog from
// (set HX_EDIT_UNBOUND_PYTHON / HX_EDIT_UNBOUND_RESOURCES to point the test at them).

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');

const paths = require('../src/paths');
const { Backend } = require('../src/backend');

const resources = paths.findResources();
const runtime = paths.resolvePython({ packaged: false });
const root = paths.backendRoot({ packaged: false });
const script = paths.backendScript({ packaged: false });
const missing = !resources ? 'no HX Edit 3.82 resources'
  : !runtime.command ? 'no Python with msgpack and Pillow'
    : !fs.existsSync(script) ? `no backend at ${script}` : null;

test('the Workbench backend serves the app\'s page and API', { skip: missing || false }, async () => {
  const backend = new Backend({
    command: runtime.command,
    args: ['-E', '-s', '-B', '-u', script, '--electron', '--port', '0', '--resources', resources],
    cwd: root,
  });
  try {
    const ready = await backend.start({ timeoutMs: 120000 });
    assert.match(ready.url, /^http:\/\/127\.0\.0\.1:\d+\/$/);

    const page = await (await fetch(ready.url)).text();
    assert.match(page, /demoTone/);
    assert.match(page, /const OLD_PAGES = new Set\(\);/);
    assert.ok(!page.includes('demo-banner'), 'the app page has no browser banner');
    assert.ok(!page.includes('window.chrome.webview = webview'), 'the app preload is the page host, not a page script');

    const boot = await (await fetch(new URL('/api/boot', ready.url))).json();
    assert.equal(boot[0].type, 'catalog');
    assert.ok(boot.some(message => message.type === 'state'));

    const action = await (await fetch(new URL('/api/action', ready.url), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'tempo', value: 120 }),
    })).json();
    assert.ok(Array.isArray(action));
    const state = action.find(message => message.type === 'state');
    assert.equal(state.state.tempo, 120);

    const assets = await fetch(new URL('/pane_controls.js', ready.url));
    assert.equal(assets.status, 200);
  } finally {
    await backend.stop();
  }
});
