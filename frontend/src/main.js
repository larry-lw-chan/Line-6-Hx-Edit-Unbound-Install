'use strict';

// HX Edit Unbound's desktop app (Electron): one window showing the Workbench, the app's own menus and dialogs for the
// library's files, and the live HX Edit NAM session on Apple Silicon. The Python backend (backend/src/workbench_demo.py
// --electron) is a child process of this one: it serves the page and its API on 127.0.0.1 and stops when this app does.

const fs = require('node:fs');
const path = require('node:path');
const { app, BrowserWindow, Menu, dialog, ipcMain, nativeImage, shell } = require('electron');

const { Backend } = require('./backend');
const { createLibrary, notice } = require('./library');
const live = require('./live');
const { buildTemplate } = require('./menu');
const paths = require('./paths');

const APP_NAME = 'HX Edit Unbound';
const WINDOW_TITLE = 'HX Edit Unbound — Workbench';
const PROJECT_URL = 'https://github.com/Suddl3/hx-edit-unbound';
const DOCS_URL = `${PROJECT_URL}#readme`;

let mainWindow = null;
let keyWindow = null;
let backend = null;
let backendUrl = null;
let library = null;
let liveChild = null;
let quitting = false;
let stopping = false;
let devTools = false;

// ---- the app's own settings and log -----------------------------------------------------------------------------

function configPath() {
  return path.join(app.getPath('userData'), 'desktop.json');
}

function loadConfig() {
  try {
    const value = JSON.parse(fs.readFileSync(configPath(), 'utf8'));
    return value && typeof value === 'object' ? value : {};
  } catch (error) {
    return {};
  }
}

function saveConfig(value) {
  try {
    fs.mkdirSync(path.dirname(configPath()), { recursive: true });
    fs.writeFileSync(configPath(), JSON.stringify(value, null, 2));
  } catch (error) {
    log(`could not save ${configPath()}: ${error.message}`);
  }
}

function logPath() {
  return path.join(app.getPath('userData'), 'logs', 'desktop.log');
}

function log(line) {
  const text = `[${new Date().toISOString()}] ${line}`;
  console.log(text);
  try {
    fs.mkdirSync(path.dirname(logPath()), { recursive: true });
    fs.appendFileSync(logPath(), `${text}\n`);
  } catch (error) {
    /* logging must never stop the app */
  }
}

// ---- the Workbench backend (workbench_demo.py --electron) ------------------------------------------------------

function ensureResources(config) {
  const found = paths.findResources({ override: process.env.HX_EDIT_UNBOUND_RESOURCES || config.resources || null });
  if (found) return Promise.resolve(found);
  return (async () => {
    const answer = await dialog.showMessageBox({
      type: 'info',
      title: APP_NAME,
      message: 'Find Line 6 HX Edit 3.82',
      detail: 'HX Edit Unbound reads the model catalog from Line 6 HX Edit 3.82 (HelixModelDefs.bin, HX_ModelCatalog.bin '
        + 'and HelixControls.json).\n\nIt was not found in /Applications/Line6/HX Edit.app. Install HX Edit 3.82, or '
        + 'choose its “res” folder (inside HX Edit.app › Contents › Resources) now.',
      buttons: ['Choose Folder…', 'Quit'],
      defaultId: 0,
      cancelId: 1,
    });
    if (answer.response !== 0) return null;
    const picked = await dialog.showOpenDialog({
      title: 'Choose HX Edit 3.82’s res folder',
      properties: ['openDirectory'],
    });
    if (picked.canceled || !picked.filePaths.length) return null;
    const folder = paths.normalizeResources(picked.filePaths[0]);
    if (!folder) {
      await dialog.showMessageBox({
        type: 'error',
        title: APP_NAME,
        message: 'That folder is not HX Edit 3.82’s res folder',
        detail: 'HelixModelDefs.bin, HX_ModelCatalog.bin and HelixControls.json were not found there.',
        buttons: ['OK'],
      });
      return null;
    }
    saveConfig({ ...config, resources: folder });
    return folder;
  })();
}

async function startBackend() {
  const config = loadConfig();
  const resources = await ensureResources(config);
  if (!resources) throw new Error('Line 6 HX Edit 3.82 was not found. Install it and start HX Edit Unbound again.');
  const runtime = paths.resolvePython({ packaged: app.isPackaged });
  if (!runtime.command) {
    throw new Error('No Python runtime with msgpack and Pillow was found for the Workbench backend.\n\nLooked at:\n  '
      + runtime.tried.join('\n  ')
      + '\n\nBuild the app with frontend/scripts/bundle-backend.py (the bundled runtime), or install Python 3.10 or newer '
      + 'and run: python3 -m pip install msgpack pillow');
  }
  const root = paths.backendRoot({ packaged: app.isPackaged });
  const script = path.join(root, 'src', 'workbench_demo.py');
  if (!fs.existsSync(script)) throw new Error(`The Workbench backend is missing (${script}).`);
  log(`backend: ${runtime.command} (${runtime.label})`);
  log(`resources: ${resources}`);
  log(`backend root: ${root}`);
  backend = new Backend({
    command: runtime.command,
    // --live: the Workbench edits the Helix on USB (floor_live.LiveSession). When no unit answers — or HX Edit holds
    // its USB interface — workbench_demo.py keeps the demo session and the page's banner says why.
    args: ['-E', '-s', '-B', '-u', script, '--electron', '--live', '--port', '0', '--resources', resources],
    cwd: root,
  });
  backend.on('log', line => log(line));
  const ready = await backend.start({ timeoutMs: 120000 });
  backendUrl = ready.url;
  log(`backend ready: ${ready.url}`);
  backend.on('exit', (code, signal) => {
    log(`backend exited (code ${code}, signal ${signal})`);
    if (quitting) return;
    dialog.showMessageBox({
      type: 'error',
      title: APP_NAME,
      message: 'The Workbench stopped',
      detail: `Its local server exited (code ${code}${signal ? `, ${signal}` : ''}). Details are in ${logPath()}.`,
      buttons: ['Quit'],
    }).then(() => {
      quitting = true;
      app.quit();
    });
  });
}

// ---- the window -------------------------------------------------------------------------------------------------

function openExternal(target) {
  try {
    const url = new URL(target);
    if (url.protocol === 'https:' || url.protocol === 'http:') shell.openExternal(url.href);
  } catch (error) {
    /* not a web address */
  }
}

/** The window goes only to the local Workbench: other web addresses open in the player's browser, nothing else loads. */
function guardContents(contents) {
  const origin = new URL(backendUrl).origin;
  const local = target => {
    try {
      return new URL(target).origin === origin;
    } catch (error) {
      return false;
    }
  };
  contents.on('will-navigate', (event, target) => {
    if (!local(target)) {
      event.preventDefault();
      openExternal(target);
    }
  });
  contents.setWindowOpenHandler(({ url }) => {
    openExternal(url);
    return { action: 'deny' };
  });
  contents.on('will-attach-webview', event => event.preventDefault());
  contents.session.setPermissionRequestHandler((_contents, permission, callback, details) => {
    callback(permission === 'media' && !!details && local(details.requestingUrl || ''));
  });
  contents.session.setPermissionCheckHandler((_contents, permission, requestingOrigin, details) => {
    const target = requestingOrigin || (details && details.requestingUrl) || '';
    return permission === 'media' && local(target);
  });
  contents.session.on('will-download', (event, item) => item.cancel());
}

function createWindow() {
  const window = new BrowserWindow({
    width: 1480,
    height: 940,
    minWidth: 1080,
    minHeight: 680,
    title: WINDOW_TITLE,
    backgroundColor: '#0c0d10',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: false,
      nodeIntegration: false,
      sandbox: false,
      spellcheck: false,
      devTools,
    },
  });
  mainWindow = window;
  library = createLibrary({ dialog, nativeImage, baseUrl: backendUrl, window });
  window.on('page-title-updated', event => {
    event.preventDefault();
    window.setTitle(WINDOW_TITLE);
  });
  window.once('ready-to-show', () => window.show());
  window.on('closed', () => {
    if (mainWindow === window) mainWindow = null;
  });
  guardContents(window.webContents);
  window.loadURL(backendUrl).catch(error => log(`load failed: ${error.message}`));
  return window;
}

// ---- the live HX Edit NAM session (Apple Silicon) and the TONE3000 key ------------------------------------------

function liveSupport() {
  return live.support({ srcDir: paths.backendSrcDir({ packaged: app.isPackaged }) });
}

async function launchLive() {
  if (liveChild) {
    await dialog.showMessageBox({ type: 'info', title: APP_NAME, message: 'Live HX Edit NAM is already starting.', buttons: ['OK'] });
    return;
  }
  const support = liveSupport();
  if (!support.supported) {
    await dialog.showMessageBox({ type: 'info', title: APP_NAME, message: 'Live HX Edit NAM is not available here', detail: support.reason, buttons: ['OK'] });
    return;
  }
  const runtime = paths.resolvePython({ packaged: app.isPackaged });
  if (!runtime.command) {
    await dialog.showMessageBox({ type: 'error', title: APP_NAME, message: 'No Python runtime was found', detail: 'Build the app with frontend/scripts/bundle-backend.py first.', buttons: ['OK'] });
    return;
  }
  const root = paths.backendRoot({ packaged: app.isPackaged });
  log(`live session: ${runtime.command} ${support.script}`);
  const running = live.launch({ python: runtime.command, script: support.script, cwd: root });
  liveChild = running;
  const startedAt = Date.now();
  running.child.on('error', error => {
    log(`live session could not start: ${error.message}`);
  });
  running.child.on('exit', (code, signal) => {
    if (liveChild === running) liveChild = null;
    log(`live session exited (code ${code}, signal ${signal})`);
    if (quitting || !code) return;
    // A failure while the session was starting (a missing piece, HX Edit not installed...) is worth a dialog; the
    // launcher already shows its own dialogs once it is running.
    if (Date.now() - startedAt < 4000) {
      const detail = running.output().slice(-15).join('\n') || `exit ${code}${signal ? `, ${signal}` : ''}`;
      dialog.showMessageBox({ type: 'error', title: APP_NAME, message: 'The live HX Edit NAM session stopped', detail });
    }
  });
}

function keyGuard(event) {
  return !!keyWindow && !keyWindow.isDestroyed() && event.sender === keyWindow.webContents;
}

function openToneKeyWindow() {
  if (keyWindow && !keyWindow.isDestroyed()) {
    keyWindow.focus();
    return;
  }
  keyWindow = new BrowserWindow({
    width: 560,
    height: 340,
    parent: mainWindow,
    modal: true,
    resizable: false,
    minimizable: false,
    maximizable: false,
    title: 'TONE3000 Publishable Key',
    backgroundColor: '#14161b',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'key-preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });
  keyWindow.once('ready-to-show', () => keyWindow.show());
  keyWindow.on('closed', () => { keyWindow = null; });
  keyWindow.loadFile(path.join(__dirname, 'key.html')).catch(error => log(`key window failed: ${error.message}`));
}

// ---- menus and IPC ----------------------------------------------------------------------------------------------

function fromWorkbench(event) {
  return !!mainWindow && !mainWindow.isDestroyed() && event.sender === mainWindow.webContents;
}

function send(messages) {
  if (mainWindow && !mainWindow.isDestroyed() && Array.isArray(messages) && messages.length) {
    mainWindow.webContents.send('hx:messages', messages);
  }
  return messages;
}

function tool(work) {
  return Promise.resolve()
    .then(work)
    .then(send)
    .catch(error => send(notice(error.message)));
}

function clickInPage(script) {
  if (!mainWindow || mainWindow.isDestroyed()) return Promise.resolve();
  return mainWindow.webContents.executeJavaScript(script, true).catch(error => log(`page script failed: ${error.message}`));
}

const actions = {
  importNam: () => tool(() => library.choose({ kind: 'nam' })),
  importNamFolder: () => tool(() => library.choose({ kind: 'namFolder' })),
  openNative: () => tool(() => library.openNative()),
  importJson: () => tool(() => library.importJson()),
  exportPreset: () => tool(() => library.exportPreset()),
  exportHls: () => tool(() => library.exportHls()),
  tuner: () => clickInPage("document.getElementById('tuner')?.click()"),
  toneKey: () => openToneKeyWindow(),
  revealData: () => {
    const folder = paths.dataFolder();
    try { fs.mkdirSync(folder, { recursive: true }); } catch (error) { /* already there */ }
    shell.openPath(folder);
  },
  nextPreset: () => clickInPage("window.chrome && window.chrome.webview && window.chrome.webview.postMessage(JSON.stringify({name: 'preset', value: 'next'}))"),
  reloadFloor: () => clickInPage("window.chrome && window.chrome.webview && window.chrome.webview.postMessage(JSON.stringify({name: 'reload'}))"),
  launchLive: () => launchLive(),
  openDocs: () => openExternal(DOCS_URL),
  openProject: () => openExternal(PROJECT_URL),
};

function registerIpc() {
  ipcMain.handle('hx:choose', (event, choice) => {
    if (!fromWorkbench(event)) return [];
    return library.choose(choice).catch(error => notice(error.message));
  });
  ipcMain.handle('hx:save-preset', event => {
    if (!fromWorkbench(event)) return [];
    return library.exportPreset().catch(error => notice(error.message));
  });
  ipcMain.handle('hx:key-status', event => (keyGuard(event) ? { file: live.keyFile(), saved: live.keySaved() } : null));
  ipcMain.handle('hx:key-save', (event, value) => {
    if (!keyGuard(event)) return { ok: false, error: 'Not allowed.' };
    const text = typeof value === 'string' ? value.trim() : '';
    if (!live.validKey(text)) {
      return { ok: false, error: 'Enter a Publishable Key beginning with t3k_pub_ (never a Secret Key).' };
    }
    try {
      live.writeKey(text);
      return { ok: true };
    } catch (error) {
      return { ok: false, error: error.message };
    }
  });
  ipcMain.handle('hx:key-remove', event => {
    if (!keyGuard(event)) return { ok: false, error: 'Not allowed.' };
    live.removeKey();
    return { ok: true };
  });
  ipcMain.handle('hx:key-close', event => {
    if (keyGuard(event)) keyWindow.close();
    return true;
  });
}

function installMenu() {
  const template = buildTemplate({
    actions,
    isMac: process.platform === 'darwin',
    liveSupported: liveSupport().supported,
    devTools,
    appName: APP_NAME,
  });
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

// ---- the app's life ---------------------------------------------------------------------------------------------

async function showFatal(error) {
  const detail = String((error && error.message) || error);
  log(`fatal: ${detail}`);
  try {
    await dialog.showMessageBox({
      type: 'error',
      title: APP_NAME,
      message: 'HX Edit Unbound could not start',
      detail: `${detail}\n\nDetails are in ${logPath()}.`,
      buttons: ['Quit'],
    });
  } catch (dialogError) {
    /* no display to ask on */
  }
  quitting = true;
  app.quit();
}

async function onReady() {
  devTools = !app.isPackaged || process.argv.includes('--devtools') || process.env.HX_EDIT_UNBOUND_DEVTOOLS === '1';
  app.setAboutPanelOptions({
    applicationName: APP_NAME,
    applicationVersion: app.getVersion(),
    version: `Electron ${process.versions.electron}`,
    credits: 'The Workbench editor and the live HX Edit NAM session, in one app.',
  });
  try {
    await startBackend();
  } catch (error) {
    await showFatal(error);
    return;
  }
  registerIpc();
  createWindow();
  installMenu();
  app.on('activate', () => {
    if (!mainWindow && backendUrl) createWindow();
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
  app.on('window-all-closed', () => app.quit());
  app.on('before-quit', event => {
    quitting = true;
    if (stopping) return;
    stopping = true;
    event.preventDefault();
    const running = liveChild;
    liveChild = null;
    if (running) {
      try { running.child.kill('SIGTERM'); } catch (error) { /* gone */ }
    }
    const finished = () => app.quit();
    if (backend) backend.stop().then(finished, finished);
    else finished();
  });
  app.whenReady().then(onReady).catch(showFatal);
}
