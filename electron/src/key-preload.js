'use strict';

// The TONE3000 key window's preload (context isolated): the page only sees these four calls, and it never reads a saved
// key back — the same rule as start-macos.sh --tone-key, which never shows the key's value either.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hxToneKey', {
  status: () => ipcRenderer.invoke('hx:key-status'),
  save: value => ipcRenderer.invoke('hx:key-save', value),
  remove: () => ipcRenderer.invoke('hx:key-remove'),
  close: () => ipcRenderer.invoke('hx:key-close'),
});
