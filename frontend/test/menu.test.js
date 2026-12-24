'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const { buildTemplate } = require('../src/menu');

function actionRecorder(seen) {
  return new Proxy({}, {
    get: (_target, name) => () => { seen.push(String(name)); },
  });
}

function labels(template) {
  return template.flatMap(menu => (menu.submenu || []).map(item => item.label).filter(Boolean));
}

function roles(template) {
  return template.flatMap(menu => (menu.submenu || []).map(item => item.role).filter(Boolean));
}

function item(template, label) {
  for (const menu of template) {
    const hit = (menu.submenu || []).find(entry => entry.label === label);
    if (hit) return hit;
  }
  return null;
}

test('the menus offer the library files, the Tuner and the TONE3000 key, wired to the app actions', () => {
  const seen = [];
  const template = buildTemplate({ actions: actionRecorder(seen), isMac: true, liveSupported: true, devTools: false, appName: 'HX Edit Unbound' });
  const names = labels(template);
  for (const wanted of ['Import NAM Captures…', 'Import a Folder of NAM Captures…', 'Open Helix File (HLX, HLS, HLB)…',
    'Import Preset JSON…', 'Export Preset JSON…', 'Export HX Unbound HLS…', 'Tuner', 'TONE3000 Publishable Key…',
    'Reveal Data Folder', 'Switch Demo Preset', 'Live HX Edit NAM…']) {
    assert.ok(names.includes(wanted), wanted);
  }
  item(template, 'Tuner').click();
  item(template, 'TONE3000 Publishable Key…').click();
  item(template, 'Live HX Edit NAM…').click();
  item(template, 'Import NAM Captures…').click();
  assert.deepEqual(seen, ['tuner', 'toneKey', 'launchLive', 'importNam']);
});

test('the File menu offers reloading the preset from the Helix on USB', () => {
  const seen = [];
  const template = buildTemplate({ actions: actionRecorder(seen), isMac: true, liveSupported: true, devTools: false, appName: 'HX Edit Unbound' });
  const reload = item(template, 'Reload From Helix Floor');
  assert.ok(reload, 'Reload From Helix Floor is in the menus');
  reload.click();
  assert.deepEqual(seen, ['reloadFloor']);
});

test('the live session item is disabled where it cannot run', () => {
  const template = buildTemplate({ actions: actionRecorder([]), isMac: false, liveSupported: false, devTools: false, appName: 'HX Edit Unbound' });
  assert.equal(item(template, 'Live HX Edit NAM…').enabled, false);
});

test('developer tools and reload stay out of release builds', () => {
  const release = buildTemplate({ actions: actionRecorder([]), isMac: true, liveSupported: true, devTools: false, appName: 'HX Edit Unbound' });
  assert.ok(!roles(release).includes('toggleDevTools'));
  assert.ok(!roles(release).includes('reload'));
  const dev = buildTemplate({ actions: actionRecorder([]), isMac: true, liveSupported: true, devTools: true, appName: 'HX Edit Unbound' });
  assert.ok(roles(dev).includes('toggleDevTools'));
  assert.ok(roles(dev).includes('reload'));
});

test('the app menu is macOS-only and File closes the window on macOS, quits elsewhere', () => {
  const mac = buildTemplate({ actions: actionRecorder([]), isMac: true, liveSupported: true, devTools: false, appName: 'HX Edit Unbound' });
  const win = buildTemplate({ actions: actionRecorder([]), isMac: false, liveSupported: false, devTools: false, appName: 'HX Edit Unbound' });
  assert.equal(mac[0].label, 'HX Edit Unbound');
  assert.equal(win[0].label, 'File');
  assert.ok(roles(mac).includes('quit'));
  assert.ok(roles(win).includes('quit'));
  assert.ok(roles(mac).includes('close'));
});
