# AGENTS.md

HX Edit Unbound: the standalone **Workbench** desktop editor for the Line 6 Helix Floor, with the NAM library,
Focus view, DSP meter, Tuner and the other Workbench companions. One **Electron frontend** (`frontend/`) and one
**Python backend** (`backend/`) for Windows and macOS, built over Line 6's HX Edit 3.82 catalog and a Helix Floor
running [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor) firmware.
The old macOS and Windows script launchers and the native HX Edit integrations are gone — Electron is the app on both
(the `.dmg` from `frontend/scripts/build-macos.sh`, the NSIS installer from `frontend/scripts/build-windows.py`).
HX Edit 3.82 is now only a source of its local catalog files; the app does not start or inject into it.
Player-facing docs live in `docs/` (`README-WINDOWS.md`, `README-MACOS.md`, `CHANGES.md`, the older manuals).
The Floor is optional to work here: the in-memory demo and the test suite run without any hardware.

## Layout

| Path | What it is |
|---|---|
| `frontend/` | the Electron app: `src/` (main process, preload, `bridge.js` = the page's `window.chrome.webview` host, `backend.js` = the Python child-process supervisor, `library.js`, `paths.js`, `menu.js`, `live.js`, the TONE3000 key window), `test/` (node tests), and `scripts/` (`bundle-backend.py`, `build-macos.sh`, `build-windows.py`). |
| `frontend/ui/` | all GUI assets. The standalone app serves `workbench.html` and `focus_view.html`; both load `pane_controls.js` and `floor_packs.js`, and the Workbench also loads `workbench_layout.js`. Their pictures live in `helix_model_icons/`, `focus_backgrounds/`, `nam_capture_icons/`, `nam_category_icons/` and `nav_images/`; `real_names.csv` supplies names. Old HX Edit-injected view files (`library_card.html`, `tone_card.html`, `tone_side.html`, `focus_view.js`, `nam_view.js`, `tone_view.js`, `target_binding.js`, …) remain in this folder but the standalone pages do not load them. The Python backend reads/serves the live page files through `backend/src/ui_assets.py` (a checkout's `frontend/ui`; `ui/` beside `src/` in the bundle). |
| `backend/src/` | the Python backend only: every `.py`/`.pyw` module (`workbench_demo.py`, `floor_*.py`, `nam_*.py`, …). |
| `backend/tests/` | the one pytest suite (421 tests collected; 398 pass, 23 skip on this Mac) + node probes (`*_probe.cjs`), so Node must be on PATH (pytest is configured in the root `pyproject.toml`). `conftest.py` isolates every run from the player's data. |
| `backend/requirements-dev.txt`, `backend/requirements-train.txt` | the dev packages (`msgpack`, `numpy`, `sounddevice`, `soundfile`, `pytest`, `pillow`, `pyusb`, and `libusb-package` on Windows) and the NAM training tools. |
| `docs/` | the player docs: `README-WINDOWS.md`, `README-MACOS.md`, `CHANGES.md`, `FLOOR-SETUP.md`, `FLOOR-WORKFLOW.md`, `PRODUCT-VISION.md`, `OPTIMIZE-AB.md`, `README_UPSTREAM.md`, `NOTES-portable-runtime-fr.md`, `guide/` (EN/FR manuals, PDF + HTML) and `screenshots/` (the manual and README pictures, 39 screenshots + app icon). |
| `backend/lib/` | the 9 bundled NAM converter files directly in this folder: `nam2ir.py`, `hx_ctl.py`, `hx_dfu_reboot.py`, `nam_lite.py`, `nam_pack.py`, `sasm.py`, `ssim.py`, `recips_table.json` and `LICENSE`. `backend/lib/helix-lt-nam-fit/` is a runtime clone, gitignored. |
| `.github/workflows/` | `build-macos.yml` and `build-windows.yml` are the manual/reusable desktop builds; `release.yml` runs on a `v*` tag, calls both and publishes the `.dmg` and `.exe` GitHub Release assets. |

**In the bundle `src/`, `ui/` and `lib/` sit beside each other.** The Electron bundle carries the backend at
`Contents/Resources/backend` on macOS and `resources\backend` on Windows (`src/`, `ui/`, `lib/`). In a checkout the
Python is in `backend/src` and the GUI pages in `frontend/ui`; `ui_assets.UI` resolves both layouts, so read the pages
and pictures through it (not `ROOT.parent`). The converter is `backend/lib/nam2ir.py` in a checkout; the bundle stages it
as `lib/` beside `src/`. Keep that shape when you package.

## How the app fits together

- Two pages speak the same protocol: `workbench.html` (the editor) and `focus_view.html` (Focus Mode / Focus view).
  The page posts `{name, value}` asks (`select`, `set`, `model`, `add`, `capture`, `snapshot`, `preset`, `undo`,
  `redo`, `menu`, `exit`, …) and receives `{type, …}` messages (`catalog`, `state`, `dsp`, `notice`, …).
- The pages, their JS and the pictures they show live in `frontend/ui/` (not in `backend/src`): Python finds the
  folder through `ui_assets.UI` (`frontend/ui` in a checkout, `ui/` beside `src/` in the Electron bundle). A new GUI
  asset goes there, and `bundle-backend.py` copies the whole `frontend/ui` folder.
- The standalone pages are self-contained. `workbench.html` loads `pane_controls.js`, `workbench_layout.js` and
  `floor_packs.js` before its inline script; `focus_view.html` loads `pane_controls.js` and `floor_packs.js` before
  its own. The old injection-only files in `frontend/ui/` still have guard tests, but they are not part of the app's
  page wiring.
- `workbench.py` and `focus_view.py` build the catalog, library, layout and view data. `workbench_demo.py` is the
  HTTP host and owns the demo session; `floor_live.py` owns the live USB session. `nam_catalog.py`, `floor_*.py` and
  `nam_*.py` are supporting modules.
- `workbench_demo.py` serves the whole app over HTTP with an in-memory preset, no Floor and no HX Edit running:
  pages at `/` and `/focus`, JSON API under `/api/` (`/api/boot`, `/api/action`, `/api/preset`). The Electron app runs
  `workbench_demo.py --electron --live` and its `preload.js` + `bridge.js` play the `window.chrome.webview` host.
- **The live Workbench over USB** (`--live`): `floor_usb.py` speaks the unit's MessagePort streams and the editor
  service (0x14 load preset, 0x15 set / 0x16 get edit buffer, 0x17 current preset, 0x47 save preset, 0x4f the HX
  Unbound identify query, librarian 0x01 preset list) over interface 0 with pyusb (HX Edit's own
  `libusb-1.0.0.dylib` on macOS, `libusb-package`'s DLL on Windows); `helix_blob.py` is
  the "l6-helix" edit-buffer blob (two DSP grids of 20 entries, the `.models` sections, the snapshots); `floor_live.py`
  is `LiveSession`, a `DemoSession` subclass that builds the page's state from the blob and writes the page's asks back
  (params, `@enabled`, models, add/remove/move, tempo, preset load, undo/redo, snapshots, the routing ends, and save
  after the page's confirmation — a flash write). A 5-second `/api/live` poll adopts unit-side changes (a preset
  switch, a knob move) and makes the page load the fresh state. Captures, IR slots and `assign` are still notices.
  Model ids are HX Edit's `res/Helix.sym` table (its position is the id) plus the NAM blocks the firmware
  declares in its 0x4f reply. **HX Edit holds the same USB interface**: with it running, `--live` falls back to the demo
  session and `/api/live` says why (the page's banner shows it).
- The app is a standalone Electron app: there is no native platform layer and no HX Edit launcher/injection. The old
  C#/ObjC/Frida helpers (`frontend/platform`), `start-hx-edit-nam*`, and the native pane / TONE3000 browser drivers are
  gone. OS differences are limited to small capability branches (resource lookup, the libusb backend, data paths).
- In a checkout the Electron app runs `backend/src` live (`frontend/src/paths.js`); `frontend/build/backend` is
  gitignored build output from `frontend/scripts/bundle-backend.py`, only for the packaged app.

## Verified commands

Python: `.venv/bin/python` has `msgpack`, `pillow`, `numpy`, `pytest` and `pyusb` (all of `requirements-dev.txt`
except the audio-only packages and the Windows-only `libusb-package`).

```bash
# one suite, no module-name clashes (pyproject.toml pins testpaths): 398 passed, 23 skipped on this Mac
.venv/bin/python -m pytest -q --tb=no
cd frontend && npm test                    # node --test: 40 pass
node --check <file.js>                     # page JS (the inline <script> of workbench.html / focus_view.html must be cut out first)
.venv/bin/python backend/src/workbench_demo.py --no-browser --port 8765    # / and /focus answer 200; needs no hardware
HX_EDIT_RES="/Applications/Line6/HX Edit.app/Contents/Resources" .venv/bin/python -m pytest \
    backend/tests/test_floor_capture_set_contract.py -q                    # the Floor-tool contract: needs HX Edit's res
```

The suite is green on this Mac (398 passed, 23 skipped at this checkout).

Building: `bash frontend/scripts/build-macos.sh` (dmg) and `python frontend/scripts/build-windows.py` (NSIS
installer, run on Windows) both bundle the Python runtime, and are what `.github/workflows/build-macos.yml` and
`.github/workflows/build-windows.yml` run (both reusable). `.github/workflows/release.yml` runs on a `v*` tag: it calls
both build workflows and publishes the installers on the GitHub Release. `bundle-backend.py` copies `backend/src`, `frontend/ui`, the converter and
a uv Python runtime (macOS: bin/python3.13; Windows: python.exe + the libusb-package DLL), and
installs the runtime packages (Windows: msgpack, Pillow, pyusb, libusb-package). Rebuilding the Electron bundle starts by deleting managed files in `frontend/build/backend`
(`clean()` in `bundle-backend.py`), so `--skip-runtime` wipes a runtime earlier runs bundled.

This Mac has real HX Edit 3.82 data at `/Applications/Line6/HX Edit.app/Contents/Resources`
(`HelixModelDefs.bin`, `HX_ModelCatalog.bin`, `HelixControls.json`) for checks against the real catalog. Those msgpack
files use NUL-terminated keys: `focus_view._clean()` strips the trailing `\0`, `nam_catalog` reads raw `'\0'` keys.

## Contracts that bite

- **Most tests are source-text guards.** `backend/tests/test_workbench*.py`, `test_workbench_demo.py`,
  `test_target_binding.py`, `test_clear_protection.py` and friends assert exact snippets inside `workbench.html`,
  `focus_view.js` and the Python modules. Editing those files means updating the matching assertions
  in the same change. They are the specification of the page/CLI wiring, so read them before rewriting a block they cover.
- **Tests never touch the player's data.** `backend/tests/conftest.py` points `LOCALAPPDATA` at a temp dir and clears
  `HX_EDIT_NAM_*` before importing the app modules (they compute their paths at import time). Keep new tests inside
  that isolation; nothing may read or write the real `~/Library/Application Support/HX Edit NAM` or `%LOCALAPPDATA%`.
- **GUI assets live in `frontend/ui/`; Python assets live next to the Python that reads them.** Python finds the pages
  and their pictures through `backend/src/ui_assets.py` (`ui_assets.UI`: `frontend/ui` in a checkout, `ui/` beside
  `src/` in the bundle). `ROOT`-relative folders inside `backend/src` are still looked up with `Path(__file__)`, so
  moving a Python module out of `src/` means fixing its asset lookups too.
- **No firmware, installers, keys or art in commits.** `*.dmg`, `*.pkg`, `*Setup*.zip`, `HX-Edit-Unbound-Setup*.exe`,
  `**/art/`, `**/settings.json`, `**/tone3000-publishable-key`, `frontend/node_modules/`, `frontend/build/backend/` are
  gitignored (see `.gitignore`); big installers go to GitHub Releases.
- `.gitattributes` keeps LF on `*.sh`/`*.command`/`*.yml` and CRLF on `*.bat`/`*.cmd`/`*.ps1`/`*.iss` — don't let an
  editor flip line endings on those.
- **Offline by default.** The Workbench, the demo and the test suite run with no network and no Floor; the network is
  only for optional downloads the app offers and build tooling. Keep it that way: the catalog comes from HX Edit's
  local `res` folder.

## Finishing a change

1. Put platform-neutral Python in `backend/src` (one copy, no per-system duplicates); Electron code in
   `frontend/src`; pages, their JS and pictures in `frontend/ui`.
   Refresh the doc that names the behaviour (`README.md`, `frontend/README.md`, `docs/*.md`).
2. Update the guard tests your edit broke, and add a test where the change is a behaviour (the demo/Electron tests
   are the cheap place to assert wiring; `backend/tests` is where the page and Floor contracts are pinned).
3. Run: `pytest`, `node --check` on the JS you touched, and
   `npm test` in `frontend/` when you touched `frontend/`. For a page change, load `/` and `/focus` from the demo
   server too.
4. Remove scratch files and `__pycache__`/`.pytest_cache` you created; review `git diff` (moved files show as renames
   when staged) — no stray leftovers, no new failures.
