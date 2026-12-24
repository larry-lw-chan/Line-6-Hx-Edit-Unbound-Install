'use strict';

// The desktop app's menus (frontend/src/main.js sets them). Plain objects: node --test can check the shape without a
// running Electron.

/**
 * @param {{actions: Record<string, Function>, isMac: boolean, liveSupported: boolean, devTools: boolean, appName: string}} options
 */
function buildTemplate({ actions, isMac, liveSupported, devTools, appName }) {
  const item = (label, action, extra = {}) => ({ label, click: () => actions[action](), ...extra });
  const template = [];

  if (isMac) {
    template.push({
      label: appName,
      submenu: [
        { role: 'about' },
        { type: 'separator' },
        { role: 'services' },
        { type: 'separator' },
        { role: 'hide' },
        { role: 'hideOthers' },
        { role: 'unhide' },
        { type: 'separator' },
        { role: 'quit' },
      ],
    });
  }

  template.push({
    label: 'File',
    submenu: [
      item('Import NAM Captures…', 'importNam'),
      item('Import a Folder of NAM Captures…', 'importNamFolder'),
      { type: 'separator' },
      item('Open Helix File (HLX, HLS, HLB)…', 'openNative'),
      item('Import Preset JSON…', 'importJson'),
      item('Export Preset JSON…', 'exportPreset', { accelerator: 'CmdOrCtrl+S' }),
      item('Export HX Unbound HLS…', 'exportHls'),
      { type: 'separator' },
      item('Reload From Helix Floor', 'reloadFloor'),
      item('Live HX Edit NAM…', 'launchLive', { enabled: liveSupported }),
      { type: 'separator' },
      isMac ? { role: 'close' } : { role: 'quit' },
    ],
  });

  template.push({
    label: 'Edit',
    submenu: [
      { role: 'undo' },
      { role: 'redo' },
      { type: 'separator' },
      { role: 'cut' },
      { role: 'copy' },
      { role: 'paste' },
      { role: 'selectAll' },
    ],
  });

  template.push({
    label: 'Workbench',
    submenu: [
      item('Tuner', 'tuner', { accelerator: 'CmdOrCtrl+T' }),
      { type: 'separator' },
      item('TONE3000 Publishable Key…', 'toneKey'),
      item('Reveal Data Folder', 'revealData'),
      { type: 'separator' },
      item('Switch Demo Preset', 'nextPreset'),
    ],
  });

  template.push({
    label: 'View',
    submenu: [
      { role: 'resetZoom' },
      { role: 'zoomIn' },
      { role: 'zoomOut' },
      { type: 'separator' },
      { role: 'togglefullscreen' },
      ...(devTools ? [{ type: 'separator' }, { role: 'reload' }, { role: 'forceReload' }, { role: 'toggleDevTools' }] : []),
    ],
  });

  template.push({
    label: 'Window',
    submenu: isMac
      ? [{ role: 'minimize' }, { role: 'zoom' }, { type: 'separator' }, { role: 'front' }]
      : [{ role: 'minimize' }, { role: 'close' }],
  });

  template.push({
    label: 'Help',
    submenu: [
      item('HX Edit Unbound Documentation', 'openDocs'),
      item('HX Edit Unbound on GitHub', 'openProject'),
      ...(isMac ? [] : [{ type: 'separator' }, { role: 'about' }]),
    ],
  });

  return template;
}

module.exports = { buildTemplate };
