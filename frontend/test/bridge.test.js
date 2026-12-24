'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const { createBridge } = require('../src/bridge');

function recorder(responses = {}) {
  const calls = [];
  const fetchImpl = async (url, options = {}) => {
    calls.push({ url, options });
    const key = Object.keys(responses).find(match => url.endsWith(match));
    return { ok: true, json: async () => (key ? responses[key] : []) };
  };
  return { calls, fetchImpl };
}

const tick = () => new Promise(resolve => setTimeout(resolve, 5));

test('postMessage sends the page action to the backend and delivers its messages', async () => {
  const { calls, fetchImpl } = recorder({ '/api/action': [{ type: 'state', state: { blocks: [] } }] });
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl });
  const got = [];
  bridge.webview.addEventListener('message', event => got.push(event.data));
  bridge.webview.postMessage(JSON.stringify({ name: 'set', value: { key: 'Drive', value: 3 } }));
  await tick();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'http://127.0.0.1:9999/api/action');
  assert.equal(calls[0].options.method, 'POST');
  assert.deepEqual(JSON.parse(calls[0].options.body), { name: 'set', value: { key: 'Drive', value: 3 } });
  assert.deepEqual(got, [{ type: 'state', state: { blocks: [] } }]);
});

test('actions are sent one at a time, in order', async () => {
  const order = [];
  const fetchImpl = async (url, options = {}) => {
    order.push(JSON.parse(options.body).name);
    await new Promise(resolve => setTimeout(resolve, order.length === 1 ? 15 : 0));
    return { ok: true, json: async () => [] };
  };
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl });
  bridge.webview.postMessage(JSON.stringify({ name: 'first' }));
  bridge.webview.postMessage(JSON.stringify({ name: 'second' }));
  await bridge.action({ name: 'third' });
  assert.deepEqual(order, ['first', 'second', 'third']);
});

test('choose requests go to the app and what it returns reaches the page', async () => {
  const { calls, fetchImpl } = recorder({});
  const invoked = [];
  const bridge = createBridge({
    baseUrl: 'http://127.0.0.1:9999',
    invoke: async (channel, payload) => { invoked.push([channel, payload]); return [{ type: 'library', library: { rows: [] } }]; },
    fetchImpl,
  });
  const got = [];
  bridge.webview.addEventListener('message', event => got.push(event.data));
  bridge.webview.postMessage(JSON.stringify({ name: 'choose', value: { kind: 'nam' } }));
  await tick();
  assert.deepEqual(invoked, [['hx:choose', { kind: 'nam' }]]);
  assert.equal(calls.length, 0);
  assert.deepEqual(got, [{ type: 'library', library: { rows: [] } }]);
});

test('boot asks the backend for the demo state once the page has loaded', async () => {
  const { calls, fetchImpl } = recorder({ '/api/boot': [{ type: 'catalog', catalog: {} }] });
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl });
  const got = [];
  bridge.webview.addEventListener('message', event => got.push(event.data));
  await bridge.boot();
  assert.equal(calls[0].url, 'http://127.0.0.1:9999/api/boot');
  assert.deepEqual(got, [{ type: 'catalog', catalog: {} }]);
});

test('the Focus view is another page of the same session: a demoNavigate message moves the window there and back', async () => {
  const { fetchImpl } = recorder({ '/api/action': [{ type: 'demoNavigate', href: '/focus' }] });
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl });
  const moved = [], got = [];
  const previous = global.window;
  global.window = { location: { assign: href => moved.push(href) } };
  try {
    bridge.webview.addEventListener('message', event => got.push(event.data));
    bridge.webview.postMessage(JSON.stringify({ name: 'menu', value: 'focus' }));
    await tick();
  } finally {
    global.window = previous;
  }
  assert.deepEqual(moved, ['http://127.0.0.1:9999/focus']);    // (/focus: Focus Mode's own page, same backend)
  assert.deepEqual(got, []);                                   // (the page is replaced: the page itself is not handed it)
});

test('messages from the app menus are delivered like the backend\'s own', () => {
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl: async () => ({ json: async () => [] }) });
  const got = [];
  bridge.webview.addEventListener('message', event => got.push(event.data));
  bridge.deliver([{ type: 'notice', text: 'Preset JSON exporté.' }]);
  assert.deepEqual(got, [{ type: 'notice', text: 'Preset JSON exporté.' }]);
});

test('a backend that stops answering becomes a notice, not a crash', async () => {
  const failing = async () => { throw new Error('connect ECONNREFUSED'); };
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl: failing });
  const got = [];
  bridge.webview.addEventListener('message', event => got.push(event.data));
  bridge.webview.postMessage(JSON.stringify({ name: 'undo' }));
  await bridge.action({ name: 'undo' });
  assert.ok(got.length >= 1);
  assert.ok(got.every(message => message.type === 'notice'));
});

test('malformed posts are ignored', () => {
  const bridge = createBridge({ baseUrl: 'http://127.0.0.1:9999', invoke: async () => [], fetchImpl: async () => ({ json: async () => [] }) });
  assert.doesNotThrow(() => {
    bridge.webview.postMessage('not json');
    bridge.webview.postMessage(JSON.stringify({ value: 1 }));
    bridge.webview.postMessage(null);
  });
});
