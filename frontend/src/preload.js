'use strict';

// The Workbench window's preload: it is the page's host (workbench.html reads window.chrome.webview when its script
// runs, as it does in HX Edit's pane on Windows and in workbench_demo.py's browser page).

const { ipcRenderer } = require('electron');
const { createBridge } = require('./bridge');

const bridge = createBridge({
  baseUrl: window.location.origin,
  invoke: (channel, payload) => ipcRenderer.invoke(channel, payload),
});

// Results of the app's own menus and dialogs (File > Import NAM Captures..., Workbench > Tuner, ...) go to the page
// as if its host had sent them.
ipcRenderer.on('hx:messages', (_event, messages) => bridge.deliver(messages));

const chrome = window.chrome || (window.chrome = {});
chrome.webview = bridge.webview;

// The page's Save button (top bar) writes nothing to the Floor offline: in the app it exports the preset as JSON, as
// the browser demo's banner did and as File > Export Preset JSON... does (the same key, Cmd/Ctrl+S, is the menu's).
document.addEventListener('click', event => {
  const target = event.target;
  const button = target && typeof target.closest === 'function' ? target.closest('#save') : null;
  if (!button) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  ipcRenderer.invoke('hx:save-preset')
    .then(messages => { if (messages) bridge.deliver(messages); })
    .catch(error => bridge.deliver([{ type: 'notice', text: `The preset could not be exported: ${error.message}` }]));
}, true);

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => bridge.boot());
else bridge.boot();
