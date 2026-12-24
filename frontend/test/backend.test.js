'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const os = require('node:os');

const { Backend, parseReadyLine } = require('../src/backend');

const FAKE_SERVER = `
process.stdout.write('HX_EDIT_UNBOUND_READY {"url":"http://127.0.0.1:65535/","port":65535}\\n');
process.stdin.resume();
process.stdin.on('end', () => process.exit(0));
`;

test('parseReadyLine reads the backend ready line and nothing else', () => {
  assert.deepEqual(
    parseReadyLine('HX_EDIT_UNBOUND_READY {"url":"http://127.0.0.1:1234/","port":1234}'),
    { url: 'http://127.0.0.1:1234/', port: 1234 },
  );
  assert.equal(parseReadyLine('Workbench demo: http://127.0.0.1:1234/'), null);
  assert.equal(parseReadyLine('HX_EDIT_UNBOUND_READY {oops'), null);
  assert.equal(parseReadyLine('HX_EDIT_UNBOUND_READY {"url":"x"}'), null);
  assert.equal(parseReadyLine(undefined), null);
});

test('Backend starts, reports its url, and stops when its stdin closes', async () => {
  const backend = new Backend({ command: process.execPath, args: ['-e', FAKE_SERVER], cwd: os.tmpdir() });
  const ready = await backend.start({ timeoutMs: 15000 });
  assert.equal(ready.url, 'http://127.0.0.1:65535/');
  assert.equal(ready.port, 65535);
  await backend.stop({ graceMs: 1000 });
  assert.equal(backend.child, null);
  assert.equal(backend.url, null);
});

test('Backend rejects with what the process printed when it stops before ready', async () => {
  const backend = new Backend({
    command: process.execPath,
    args: ['-e', "console.error('HX Edit resources were not found'); process.exit(3);"],
    cwd: os.tmpdir(),
  });
  await assert.rejects(backend.start({ timeoutMs: 15000 }), error => error.message.includes('HX Edit resources were not found'));
});

test('Backend emits its log lines to the app', async () => {
  const backend = new Backend({
    command: process.execPath,
    args: ['-e', "console.log('hello from the backend');" + FAKE_SERVER],
    cwd: os.tmpdir(),
  });
  const lines = [];
  backend.on('log', line => lines.push(line));
  await backend.start({ timeoutMs: 15000 });
  await backend.stop({ graceMs: 1000 });
  assert.ok(lines.some(line => line.includes('hello from the backend')));
});
