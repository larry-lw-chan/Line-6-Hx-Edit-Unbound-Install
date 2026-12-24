# HX Edit Unbound — desktop app (Electron)

The desktop app: the **Workbench** editor in its own window, with the app's own menus and file dialogs, the Python
backend beside it (`../backend`, one backend for Windows and macOS), and — on Apple Silicon — the **live HX Edit NAM**
session. This is the repository's frontend; `../backend` is everything it runs.

It carries a Python runtime of its own, so a player needs nothing but the app and Line 6 HX Edit 3.82. On macOS this
app is the whole product (the installer, the live session and the key window are all inside it); Windows runs the same
Electron app (the Workbench and the live Workbench over USB; the Apple Silicon live HX Edit NAM session is macOS only).

The Workbench is **live over USB**: the app starts its backend with `--live`, so with HX Edit closed the editor shows the
preset that is on the Helix and writes the edits to the unit's edit buffer (`../backend/src/floor_live.py`, over
`floor_usb.py` and `helix_blob.py`). With HX Edit running (it holds the same USB interface) or no Helix on USB, the
backend keeps the offline demo session and the page's banner says why.

## What is inside

| Part | Where | What it does |
|---|---|---|
| Electron main process | `src/main.js` | the window, the menus, the backend child process, the live session, the TONE3000 key window |
| Preload | `src/preload.js`, `src/bridge.js` | is the page's host: `window.chrome.webview` over the backend's HTTP API, `choose` requests to the app's dialogs |
| Library and files | `src/library.js` | the app's dialogs and uploads/downloads: NAM captures and folders, pictures (resized to 256 px), preset JSON, HLX/HLS/HLB, captures |
| Backend supervisor | `src/backend.js` | starts `workbench_demo.py --electron`, reads its ready line, stops it cleanly |
| Paths and runtimes | `src/paths.js` | finds the backend, the Python runtime and HX Edit 3.82's `res` folder (checkout and packaged) |
| Live session and key | `src/live.js` | `start-hx-edit-nam-macos.py` (Apple Silicon) and the TONE3000 key file |
| Live Workbench over USB | `../backend/src/floor_live.py` | `workbench_demo.py --live`: the Helix's own preset in the editor (HX Edit must be closed) |
| Pages and their pictures | `ui/` | `workbench.html`, `focus_view.html`, their JavaScript, the library/tone cards and the icon/background folders; the backend serves them from here (`../backend/src/ui_assets.py`) |
| Menus | `src/menu.js` | File (library files, preset JSON, HLS), Workbench (Tuner, TONE3000 key, demo preset), View, Window, Help |
| TONE3000 key window | `src/key.html`, `src/key-preload.js` | save or remove the Publishable Key; a saved key is never shown again |
| Bundler | `scripts/bundle-backend.py` | builds `vendor/backend`: Python runtime, `backend/src` + `frontend/ui` + `frontend/platform/<host>`, converter, live pieces (macOS) |
| Packager | `scripts/build-macos.sh`, `scripts/build-windows.py`, `scripts/after-pack.js` | `electron-builder` `.dmg` + `.zip` on macOS, the NSIS `.exe` on Windows (ad-hoc signed on macOS when no Developer ID is set) |

### `vendor/backend` (packaged as `Contents/Resources/backend`)

```
vendor/backend/
  runtime/           python-build-standalone 3.13.7 (installed with uv) + msgpack, Pillow, pyusb (+ frida on macOS,
                     libusb-package on Windows); bin/python3.13 on macOS, python.exe on Windows
  src/               backend/src: the Python modules only (workbench_demo.py, focus_view.py, …)
  ui/                frontend/ui: the pages (HTML), their JavaScript and pictures
  platform/<host>/   frontend/platform/macos or platform/windows: the host's native helpers and sources
  lib/helix-lt-nam/  converter tools: workbench_demo.py and start-hx-edit-nam-macos.py look in lib/ (beside src/)
  src/gadget.dylib, src/tone-browser-macos.dylib   the live HX Edit NAM session (macOS arm64)
  art/               optional picture pack (--with-art)
  manifest.json      what the bundle holds
```

## Run it from a checkout

```bash
cd frontend
npm install
npm start
```

In a checkout the app uses, in order:

* the backend sources in `../backend` — the live Python files, always (`backend/src`); the copy inside
  `frontend/vendor/backend` is only for the packaged app (set `HX_EDIT_UNBOUND_BACKEND="$PWD/frontend/vendor/backend"` to
  run that bundled layout on purpose, which is also how the live session's `gadget.dylib` / `tone-browser-macos.dylib`
  are picked up in a checkout);
* the GUI files in `ui/` — the pages, their JavaScript and pictures (`backend/src/ui_assets.py` finds them there, or
  `ui/` beside `src/` in the bundle);
* the native helpers in `platform/` — the C#/ObjC sources, the Frida scripts and the committed `NamLibrary.exe`;
  `ui_assets.PLATFORM` finds them there, or `platform/` beside `src/` in the bundle;
* the Python in `vendor/backend/runtime` if bundled, else a `.venv` in the project or in an existing install, else
  `python3` on the PATH — each checked for `msgpack` and `Pillow`;
* HX Edit 3.82's `res` folder (`/Applications/Line6/HX Edit.app/Contents/Resources` and the usual places); if it is
  not there the app asks for it once and remembers the answer in `~/Library/Application Support/HX Edit Unbound/desktop.json`.
  HX Edit Unbound itself only needs that folder — HX Edit does not have to run.

On a Mac whose `python3` has no `msgpack`/`Pillow`, either `brew install python@3.13` then
`python3.13 -m pip install -r ../backend/requirements-dev.txt`, or point the app at one:

```bash
HX_EDIT_UNBOUND_PYTHON=/path/to/python3 npm start
```

| Environment variable | Effect |
|---|---|
| `HX_EDIT_UNBOUND_PYTHON` | the Python to run the backend with (tried first) |
| `HX_EDIT_UNBOUND_RESOURCES` | HX Edit 3.82's `res` folder (wins over the saved choice) |
| `HX_EDIT_UNBOUND_BACKEND` | the backend folder to use (instead of `backend/` in a checkout, or the packaged `backend/`) |
| `HX_EDIT_UNBOUND_DEVTOOLS=1` | View → Developer Tools and Reload in a packaged build |

## Tests

```bash
cd frontend  && npm test                    # node:test: paths, backend, bridge, live, menus, and a real backend smoke test
cd ../backend && python3 -m pytest tests    # the backend's own tests, embedded page + server included
```

The smoke test starts `workbench_demo.py --electron` and speaks to it over HTTP; it is skipped when this machine has no
Python with `msgpack`/`Pillow` or no HX Edit 3.82 `res` folder.

## Build the self-contained macOS app

```bash
bash frontend/scripts/build-macos.sh
```

It bundles the backend and its Python runtime into `frontend/vendor/backend`, then writes
`frontend/dist/HX-Edit-Unbound-<version>-mac-<arch>.dmg` and `.zip` (the `.app` also stays in `frontend/dist/mac-<arch>/`).
Run it on the Mac whose architecture the app is for (`arm64` on Apple Silicon, `x64` on Intel; `HX_UNBOUND_ARCH=…`
names it explicitly). Options pass through to the bundler: `--skip-runtime`, `--skip-live`, `--with-art`.

Needs:

* **macOS 11 or newer**, Node 22 or newer and npm (`npm install` happens on the first build);
* **uv** for the Python runtime (`curl -LsSf https://astral.sh/uv/install.sh | sh`) — it installs
  python-build-standalone, the runtime the app carries;
* Xcode command line tools (`clang`, `codesign`) for the live session's TONE3000 pane;
* network access the first time (runtime, wheels, Frida Gadget, electron-builder's tools).

Without `uv` or network, `python3 scripts/bundle-backend.py --skip-runtime` bundles the app files only; the app then
runs on a Python already on the machine (see above) — still one window, no browser, no terminal.

The build ad-hoc signs the app (`scripts/after-pack.js`) so it starts on Apple Silicon and opens with the usual
"unidentified developer" right-click → Open on Intel. A Developer ID (`CSC_LINK`/`CSC_NAME`) or notarisation is the
player's own step for distribution.

### Dependencies and `npm audit`

`npm audit` reports nothing: `electron-builder@26.18.0` (and its `app-builder-lib`, `dmg-builder`,
`electron-builder-squirrel-windows`, `@electron/universal`, `node-gyp`) still asks for `minimatch@^9|^10`,
`semver@~7.7.3` and `tar@^7`, whose patched releases only exist in newer majors (`minimatch@11.0.8+`, `semver@7.8.6`,
`tar@8.1+`). `overrides` in `package.json` pins those three to the patched versions; all three keep the APIs used
(`minimatch`, `Minimatch`, `tar.extract`, `tar.create`, the `semver` 7 API), and a full `bash scripts/build-macos.sh`
runs with them. When electron-builder's own ranges move to patched versions, the `overrides` block can be dropped —
`npm audit` will say so.

## The live HX Edit NAM session (Apple Silicon)

**File → Live HX Edit NAM…** starts `backend/src/start-hx-edit-nam-macos.py` with the app's bundled runtime: it launches a
private copy of HX Edit 3.82 with Frida Gadget and the TONE3000 pane.
Needs the pieces `scripts/bundle-backend.py` builds (`src/gadget.dylib`, `src/tone-browser-macos.dylib`), HX Edit 3.82
in `/Applications/Line6/HX Edit.app`, and an Apple Silicon Mac. The menu item is disabled (with the reason shown) where
it cannot run; the Workbench works on every Mac, Intel included.

**Workbench → TONE3000 Publishable Key…** saves the key to
`~/Library/Application Support/HX Edit NAM/tone3000-publishable-key` (the file `tone_preview.py` reads), or removes it.
Only `t3k_pub_…` keys are accepted, and a saved key is never shown again.

## Windows

Windows runs this Electron app too: the same Workbench and the live Workbench over USB, with the app's own Windows
Python runtime (x64). The Apple Silicon live HX Edit NAM session is macOS only; its menu item stays disabled here.

```powershell
cd frontend
npm install
npm run dist:win                                   # bundles the Windows runtime, then electron-builder's NSIS installer
```

It needs Windows x64, Node.js 22+, npm, uv and a Python 3.10+ to run the bundler (`scripts/build-windows.py`, which
calls `bundle-backend.py --arch x64`). The result is `frontend\dist\HX-Edit-Unbound-<version>-win-x64.exe`.
`bundle-backend.py --skip-runtime` still exists for a build that uses a Python already on the machine (`py`/`python`,
or a `.venv` beside `frontend\` or `backend\`, with `msgpack` and `Pillow`). The app looks for HX Edit's `res` folder
in `%ProgramFiles%\Line6\HX Edit\res` or `%LOCALAPPDATA%\HX Edit NAM`; the live Workbench over USB uses the
`libusb-package` DLL bundled beside it.

## Where things are kept

* `~/Library/Application Support/HX Edit Unbound/` — the app's own `desktop.json` (saved `res` folder) and
  `logs/desktop.log` (backend output, start-up details). `%APPDATA%\HX Edit Unbound\` on Windows.
* `~/Library/Application Support/HX Edit NAM/` — the Python side's data (settings, library, TONE3000 key), the same
  folder the macOS scripts use. `%LOCALAPPDATA%\HX Edit NAM\` on Windows.

## How it talks to the page

`workbench.html` was written for HX Edit's WebView2 pane: it posts `{name, value}` messages to `window.chrome.webview`
and receives `{type, …}` messages back. In the browser demo (`workbench_demo.py` without `--electron`) a script
injected into the page plays that host; in the app it is `src/preload.js`:

```
workbench.html  ⇄  window.chrome.webview (preload / bridge.js)  ⇄  http://127.0.0.1:<port>/api/*  (workbench_demo.py --electron)
                          │
                          └── hx:choose (IPC) ──▶ src/main.js: file dialogs, picture resize, upload/download
```

The backend prints one ready line on stdout (`HX_EDIT_UNBOUND_READY {"url": …, "port": …}`), and stops by itself when
its stdin closes — so it cannot outlive the app. `--electron` serves `workbench_demo.embedded_page()`: the same offline
Workbench page without the browser's banner and file inputs.

**Editor | Focus** in the Workbench's top bar opens the **Focus view** (`/focus`): Focus Mode's own page
(`focus_view.html`) in the same window and the same session — the preset, the block you picked and the undo history are
the same, and its **Editor** button comes back. The backend answers those two asks (`menu` `focus`, `exit`) with
`{type: "demoNavigate", href}` and the bridge moves the window there; the browser demo's host does the same.
