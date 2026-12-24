'use strict';

// The TONE3000 key window's preload (context isolated): the page only sees these four calls, and it never reads a saved
// key back — a saved key's value is never shown again once it is stored.

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hxToneKey', {
  status: () => ipcRenderer.invoke('hx:key-status'),
  save: value => ipcRenderer.invoke('hx:key-save', value),
  remove: () => ipcRenderer.invoke('hx:key-remove'),
  close: () => ipcRenderer.invoke('hx:key-close'),
});
