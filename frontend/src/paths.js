'use strict';

// Where the desktop app's pieces are, on a developer checkout and inside a packaged app (Contents/Resources on macOS,
// resources\ on Windows). Kept free of Electron imports so `node --test` can check it without a display.

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

// The Python side's own folder (nam_library.FOLDER, tone_preview.KEY_FILE).
const APP_DATA_FOLDER = 'HX Edit NAM';
// The files HX Edit 3.82's res folder is recognised by (workbench_demo.find_resources looks for the same three).
const RESOURCE_MARKERS = ['HelixModelDefs.bin', 'HX_ModelCatalog.bin', 'HelixControls.json'];
// What workbench_demo.py imports beyond the standard library: msgpack (focus_view) and Pillow (nam_catalog).
const PYTHON_IMPORTS = 'import msgpack, PIL';

function repoRoot() {
  return path.resolve(__dirname, '..', '..');
}

/** The bundled backend (frontend/vendor/backend, built by scripts/bundle-backend.py) when this checkout has one. */
function bundledBackend(root = repoRoot()) {
  const candidate = path.join(root, 'frontend', 'vendor', 'backend');
  return fs.existsSync(path.join(candidate, 'src', 'workbench_demo.py')) ? candidate : null;
}

/**
 * The folder that holds the Python backend: `src/` (the app's Python modules). In the bundle `ui/` (the pages, their
 * JS and pictures) and `platform/` (the native helpers) sit beside it; in a checkout they are `frontend/ui` and
 * `frontend/platform` and `backend/src/ui_assets.py` resolves either layout. art/ sits beside it for the optional
 * picture pack; the companion checkouts (helix-lt-nam, hx-unbound-floor)
 * live in the repository's lib/ folder. In a checkout that is backend/ — the sources themselves, never the copy inside
 * frontend/vendor/backend (its runtime is used when bundled, but its src/ is a build-time copy and would go stale as
 * soon as the sources change); to run the bundled layout on purpose (the live HX Edit NAM pieces live there), point
 * HX_EDIT_UNBOUND_BACKEND at it. In the packaged app it is Contents/Resources/backend.
 */
function backendRoot({ packaged = false, resourcesPath = process.resourcesPath, root = repoRoot(), env = process.env } = {}) {
  if (env.HX_EDIT_UNBOUND_BACKEND) return path.resolve(env.HX_EDIT_UNBOUND_BACKEND);
  if (packaged) return path.join(resourcesPath, 'backend');
  return path.join(root, 'backend');
}

function backendSrcDir(options) {
  return path.join(backendRoot(options), 'src');
}

function backendScript(options) {
  return path.join(backendSrcDir(options), 'workbench_demo.py');
}

/** A command on the PATH (or a path of its own) as an absolute path, or null when it is not there. */
function locate(command, { env = process.env, platform = process.platform } = {}) {
  if (!command) return null;
  if (command.includes('/') || command.includes('\\')) return fs.existsSync(command) ? command : null;
  const search = env.PATH || env.Path || '';
  const extensions = platform === 'win32' ? ['', '.exe', '.cmd', '.bat'] : [''];
  for (const folder of search.split(path.delimiter)) {
    if (!folder) continue;
    for (const extension of extensions) {
      const candidate = path.join(folder, command + extension);
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return null;
}

/**
 * The Pythons to try, in order: a bundled runtime (the app's own, or frontend/vendor/backend's in a checkout), then a
 * virtual environment a developer or an existing macOS install made, then the system's python3.
 */
function pythonCandidates({ packaged = false, resourcesPath = process.resourcesPath, root = repoRoot(), env = process.env, platform = process.platform, home = os.homedir() } = {}) {
  const candidates = [];
  const add = (command, label) => {
    if (command && !candidates.some(item => item.command === command)) candidates.push({ command, label });
  };
  if (env.HX_EDIT_UNBOUND_PYTHON) add(path.resolve(env.HX_EDIT_UNBOUND_PYTHON), 'HX_EDIT_UNBOUND_PYTHON');
  const windows = platform === 'win32';
  const runtimes = [];
  if (packaged) runtimes.push(path.join(resourcesPath, 'backend', 'runtime'));
  runtimes.push(path.join(root, 'frontend', 'vendor', 'backend', 'runtime'));
  for (const runtime of runtimes) {
    if (windows) add(path.join(runtime, 'python.exe'), 'bundled runtime');
    else {
      add(path.join(runtime, 'bin', 'python3.13'), 'bundled runtime');
      add(path.join(runtime, 'bin', 'python3'), 'bundled runtime');
    }
  }
  const environments = [root, path.join(root, 'backend'), path.join(home, 'Applications', 'HX Edit Unbound'),
    path.join(home, 'Applications', APP_DATA_FOLDER)];
  if (!windows) environments.push(path.join(home, 'Library', 'Application Support', APP_DATA_FOLDER));
  for (const folder of environments) {
    add(path.join(folder, '.venv', windows ? 'Scripts' : 'bin', windows ? 'python.exe' : 'python3'), 'virtual environment');
  }
  if (windows) add('python', 'python on PATH');
  else {
    add('python3', 'python3 on PATH');
    add('python', 'python on PATH');
  }
  return candidates;
}

function defaultRun(command, args) {
  return spawnSync(command, args, { encoding: 'utf8', timeout: 20000, stdio: ['ignore', 'ignore', 'pipe'] });
}

/** Whether a Python has what workbench_demo.py imports (msgpack and Pillow). `run` is for tests. */
function pythonWorks(command, { run = defaultRun } = {}) {
  try {
    const result = run(command, ['-E', '-s', '-c', PYTHON_IMPORTS]);
    return !!result && result.status === 0;
  } catch (error) {
    return false;
  }
}

/**
 * The first candidate Python that runs and has the backend's packages: {command, label}, or null with `tried` listing
 * what was looked at (the caller shows that in its error message).
 */
function resolvePython({ locateImpl = locate, run = defaultRun, ...options } = {}) {
  const tried = [];
  for (const candidate of pythonCandidates(options)) {
    const command = locateImpl(candidate.command, options);
    if (!command) { tried.push(`${candidate.command} (${candidate.label}: not found)`); continue; }
    if (pythonWorks(command, { run })) return { command, label: candidate.label, tried };
    tried.push(`${command} (${candidate.label}: needs msgpack and Pillow)`);
  }
  return { command: null, label: null, tried };
}

/** Whether a folder is HX Edit 3.82's res folder. */
function isResources(folder) {
  return !!folder && RESOURCE_MARKERS.every(name => fs.existsSync(path.join(folder, name)));
}

/** The folders that may be HX Edit 3.82's res folder here (workbench_demo.find_resources looks in the same places). */
function resourceCandidates({ env = process.env, platform = process.platform, home = os.homedir() } = {}) {
  const candidates = [];
  const add = value => { if (value && !candidates.includes(value)) candidates.push(value); };
  add(env.HX_EDIT_UNBOUND_RESOURCES);
  if (platform === 'darwin') {
    add('/Applications/Line6/HX Edit.app/Contents/Resources');
    add(path.join(home, 'Applications', 'Line6', 'HX Edit.app', 'Contents', 'Resources'));
    add(path.join(home, 'Applications', 'HX Edit.app', 'Contents', 'Resources'));
  } else if (platform === 'win32') {
    for (const variable of ['ProgramFiles(x86)', 'ProgramFiles']) {
      if (env[variable]) add(path.join(env[variable], 'Line6', 'HX Edit', 'res'));
    }
  }
  const bases = platform === 'darwin'
    ? [path.join(home, 'Library', 'Application Support'), home]
    : [env.LOCALAPPDATA || home];
  for (const base of bases) {
    add(path.join(base, APP_DATA_FOLDER, 'res'));
    add(path.join(base, APP_DATA_FOLDER, 'HX Edit', 'res'));
  }
  return candidates;
}

/** A folder the player picked (HX Edit.app, its Contents, its Resources, or res itself) as the res folder, or null. */
function normalizeResources(picked) {
  if (!picked) return null;
  const candidates = [picked, path.join(picked, 'Contents', 'Resources'), path.join(picked, 'Resources'),
    path.join(picked, 'res')];
  return candidates.map(candidate => path.resolve(candidate)).find(isResources) || null;
}

/** HX Edit 3.82's res folder: the override first (a saved choice or the environment), else the usual places. */
function findResources({ override = null, ...options } = {}) {
  const normalised = normalizeResources(override);
  if (normalised) return normalised;
  return resourceCandidates(options).find(isResources) || null;
}

/** Where the app keeps the player's settings, library and TONE3000 key (the same folder the Python side uses). */
function dataFolder({ platform = process.platform, home = os.homedir(), env = process.env } = {}) {
  const base = platform === 'darwin'
    ? path.join(home, 'Library', 'Application Support')
    : (env.LOCALAPPDATA || home);
  return path.join(base, APP_DATA_FOLDER);
}

module.exports = {
  APP_DATA_FOLDER,
  RESOURCE_MARKERS,
  backendRoot,
  backendScript,
  backendSrcDir,
  bundledBackend,
  dataFolder,
  findResources,
  isResources,
  locate,
  normalizeResources,
  pythonCandidates,
  pythonWorks,
  repoRoot,
  resolvePython,
  resourceCandidates,
};
