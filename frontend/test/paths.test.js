'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const paths = require('../src/paths');

function tempDir(prefix = 'hx-paths-') {
  return fs.mkdtempSync(path.join(os.tmpdir(), prefix));
}

function makeResources(folder) {
  fs.mkdirSync(folder, { recursive: true });
  for (const name of paths.RESOURCE_MARKERS) fs.writeFileSync(path.join(folder, name), '');
  return folder;
}

test('backendRoot is backend/ in a checkout and Resources/backend in the packaged app', () => {
  const root = tempDir();
  assert.equal(paths.backendRoot({ packaged: false, root, env: {} }), path.join(root, 'backend'));
  assert.equal(
    paths.backendRoot({ packaged: true, resourcesPath: '/Applications/HX Edit Unbound.app/Contents/Resources', root, env: {} }),
    '/Applications/HX Edit Unbound.app/Contents/Resources/backend',
  );
  assert.equal(paths.backendRoot({ packaged: true, resourcesPath: '/x', root, env: { HX_EDIT_UNBOUND_BACKEND: '/custom' } }), '/custom');
});

test('a checkout runs the backend/ sources even when a vendor bundle exists, unless HX_EDIT_UNBOUND_BACKEND says otherwise', () => {
  const root = tempDir();
  const src = path.join(root, 'frontend', 'vendor', 'backend', 'src');
  fs.mkdirSync(src, { recursive: true });
  fs.writeFileSync(path.join(src, 'workbench_demo.py'), '');
  assert.equal(paths.bundledBackend(root), path.join(root, 'frontend', 'vendor', 'backend'));
  assert.equal(paths.backendRoot({ packaged: false, root, env: {} }), path.join(root, 'backend'));
  assert.equal(paths.backendScript({ packaged: false, root, env: {} }), path.join(root, 'backend', 'src', 'workbench_demo.py'));
  const explicit = { HX_EDIT_UNBOUND_BACKEND: path.join(root, 'frontend', 'vendor', 'backend') };
  assert.equal(paths.backendRoot({ packaged: false, root, env: explicit }), path.join(root, 'frontend', 'vendor', 'backend'));
});

test('resourceCandidates looks where HX Edit 3.82 installs on macOS', () => {
  const candidates = paths.resourceCandidates({ platform: 'darwin', home: '/Users/player', env: {} });
  assert.ok(candidates.includes('/Applications/Line6/HX Edit.app/Contents/Resources'));
  assert.ok(candidates.includes('/Users/player/Applications/Line6/HX Edit.app/Contents/Resources'));
  assert.ok(candidates.includes('/Users/player/Library/Application Support/HX Edit NAM/res'));
});

test('findResources picks a res folder holding the catalog files, and the override first', () => {
  const root = tempDir();
  const home = path.join(root, 'home');
  const app = path.join(home, 'Applications', 'Line6', 'HX Edit.app');
  const res = makeResources(path.join(app, 'Contents', 'Resources'));
  fs.writeFileSync(path.join(app, 'Contents', 'Info.plist'), '');
  assert.equal(paths.findResources({ platform: 'darwin', home, env: {}, override: app }), res);
  // A stale saved override falls through to the usual places (this Mac's own HX Edit, or the temp home's).
  const fallback = paths.findResources({ platform: 'darwin', home, env: {}, override: path.join(root, 'nowhere') });
  assert.ok(fallback === res || paths.isResources(fallback));
  const found = paths.findResources({ platform: 'darwin', home: path.join(root, 'empty'), env: {} });
  assert.ok(found === null || paths.isResources(found));
});

test('normalizeResources accepts the app, its Contents, its Resources or res itself', () => {
  const root = tempDir();
  const app = path.join(root, 'HX Edit.app');
  const res = makeResources(path.join(app, 'Contents', 'Resources'));
  assert.equal(paths.normalizeResources(app), res);
  assert.equal(paths.normalizeResources(path.join(app, 'Contents')), res);
  assert.equal(paths.normalizeResources(res), res);
  assert.equal(paths.normalizeResources(path.join(root, 'nowhere')), null);
});

test('pythonCandidates prefers a bundled runtime, then environments, then PATH', () => {
  const root = tempDir();
  const candidates = paths.pythonCandidates({
    root, platform: 'darwin', home: '/Users/player', env: { HX_EDIT_UNBOUND_PYTHON: '/opt/python3' }, resourcesPath: '/res', packaged: false,
  });
  assert.equal(candidates[0].command, path.resolve('/opt/python3'));
  assert.equal(candidates[1].command, path.join(root, 'frontend', 'vendor', 'backend', 'runtime', 'bin', 'python3.13'));
  assert.ok(candidates.some(item => item.command === path.join(root, 'backend', '.venv', 'bin', 'python3')));
  assert.ok(candidates.some(item => item.command === 'python3' && item.label === 'python3 on PATH'));
});

test('resolvePython skips runtimes without msgpack and Pillow and says what it tried', () => {
  const root = tempDir();
  const bin = path.join(root, 'frontend', 'vendor', 'backend', 'runtime', 'bin');
  fs.mkdirSync(bin, { recursive: true });
  const first = path.join(bin, 'python3.13');
  const second = path.join(bin, 'python3');
  fs.writeFileSync(first, '');
  fs.writeFileSync(second, '');
  const seen = [];
  const found = paths.resolvePython({
    packaged: false, resourcesPath: '/res', root, platform: 'darwin', home: '/Users/player', env: {},
    locateImpl: command => (fs.existsSync(command) ? command : null),
    run: (command, args) => { seen.push([command, args]); return { status: command === second ? 0 : 1 }; },
  });
  assert.equal(found.command, second);
  assert.equal(seen.length, 2);
  assert.ok(seen[0][1].includes('-c'));
  assert.ok(found.tried[0].includes('needs msgpack and Pillow'));
});

test('resolvePython finds nothing gracefully', () => {
  const found = paths.resolvePython({ packaged: false, resourcesPath: '/res', root: tempDir(), platform: 'darwin', home: '/none', env: {}, locateImpl: () => null });
  assert.equal(found.command, null);
  assert.ok(found.tried.length > 0);
});

test('dataFolder is the folder the Python side uses', () => {
  assert.equal(paths.dataFolder({ platform: 'darwin', home: '/Users/player', env: {} }),
    path.join('/Users/player', 'Library', 'Application Support', 'HX Edit NAM'));
  assert.equal(paths.dataFolder({ platform: 'win32', home: '/home/player', env: { LOCALAPPDATA: '/local' } }),
    path.join('/local', 'HX Edit NAM'));
});
