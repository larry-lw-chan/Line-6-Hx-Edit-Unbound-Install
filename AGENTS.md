# AGENTS.md

HX Edit Unbound: the **Workbench** editor and companions (NAM capture library, TONE3000, Focus Mode, Levels, Tuner)
built over Line 6's HX Edit 3.82 and a Helix Floor running [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor)
firmware. One **Electron frontend** (`frontend/`) and one **Python backend** (`backend/`) for Windows and macOS.
The old macOS and Windows script launchers are gone — Electron is the app on both (the `.dmg`/`.zip` from
`frontend/scripts/build-macos.sh`, the NSIS installer from `frontend/scripts/build-windows.py`).
Player-facing docs live in `docs/` (`README-WINDOWS.md`, `README-MACOS.md`, the manuals). The Floor is optional to work
here: the in-memory demo and the test suite run without any hardware.

## Layout

| Path | What it is |
|---|---|
| `frontend/` | the Electron app: `src/` (main process, preload, `bridge.js` = the page's `window.chrome.webview` host, `library.js`, `paths.js`, `menu.js`, `live.js`, the TONE3000 key window), `ui/` (the pages, JS and pictures), `platform/` (the native GUI helpers), `test/` (node tests), `scripts/` (`bundle-backend.py`, `build-macos.sh`, `build-windows.py`), and `images/` (the screenshots the root `README.md` shows). |
| `frontend/ui/` | every GUI file: `workbench.html`, `focus_view.html`, `library_card.html`, `tone_card.html`, `tone_side.html`, their JS, the pictures they show (`helix_model_icons/`, `focus_backgrounds/`, `nam_capture_icons/`, `nam_category_icons/`, `nav_images/`) and `real_names.csv`. The Python backend reads/serves them through `backend/src/ui_assets.py` (a checkout's `frontend/ui`; `ui/` beside `src/` in the bundle). |
| `backend/src/` | the Python backend only: every `.py`/`.pyw` module (`workbench_demo.py`, `floor_*.py`, `nam_*.py`, …). |
| `frontend/platform/windows/` | the Windows native pieces only: the C# sources (`NamLibrary.cs`, `focus_view.cs`, `tone_browser.cs`, the two launchers), the committed `NamLibrary.exe` + its `.sha256`, and `prepare-hx-edit.ps1`. |
| `frontend/platform/macos/` | the macOS native pieces only: the TONE3000 pane's ObjC source (`tone_browser_macos.m`) and the Frida scripts injected into HX Edit (`nam_macos.js`, `tone_macos.js`). |
| `backend/tests/` | the one pytest suite (~1150 tests, pinned by the root `pyproject.toml`'s `[tool.pytest.ini_options]`) + node probes (`*_probe.cjs`), so Node must be on PATH. `conftest.py` isolates every run from the player's data. |
| `backend/requirements-dev.txt`, `backend/requirements-train.txt` | the dev packages (`frida`, `msgpack`, `numpy`, `sounddevice`, `soundfile`, `pytest`, `pillow`) and the NAM training tools. |
| `docs/` | the player docs: `README-WINDOWS.md`, `README-MACOS.md`, `CHANGES.md`, `FLOOR-SETUP.md`, `FLOOR-WORKFLOW.md`, `PRODUCT-VISION.md`, `OPTIMIZE-AB.md`, `README_UPSTREAM.md`, `NOTES-portable-runtime-fr.md`, `guide/` (EN/FR manuals, PDF + HTML) and `screenshots/`. |
| `lib/` | the companion checkouts both systems share: `helix-lt-nam/` (the NAM converter, `nam2ir.py` …) and `hx-unbound-floor/` (the Floor tools). `lib/helix-lt-nam-fit/` is a runtime clone, gitignored. |

**In the bundle `src/`, `ui/`, `platform/` and `lib/` sit beside each other.** The Electron bundle carries the
backend at `Contents/Resources/backend` on macOS and `resources\backend` on Windows (`src/`, `ui/`, `platform/macos/`
or `platform/windows/`, `lib/`). In a checkout the Python is in `backend/src`, the GUI pages in `frontend/ui` and the
native helpers in `frontend/platform`; `ui_assets.UI` / `ui_assets.PLATFORM` resolve both layouts, so read the pages
and native pieces through those names (not `ROOT.parent`). The converter/Floor tools are looked up as `lib/<name>` in
the backend root or its parent (`next((base / 'lib' / 'helix-lt-nam' … for base in (ROOT.parent, ROOT.parent.parent)))`)
— keep that shape when you package.

## How the app fits together

- Two pages speak the same protocol: `workbench.html` (the editor) and `focus_view.html` (Focus Mode / Focus view).
  The page posts `{name, value}` asks (`select`, `set`, `model`, `add`, `capture`, `snapshot`, `preset`, `undo`,
  `redo`, `menu`, `exit`, …) and receives `{type, …}` messages (`catalog`, `state`, `dsp`, `notice`, …).
  Shared page code: `workbench_layout.js`, `pane_controls.js`, `target_binding.js`, `focus_view.js`, `floor_packs.js`.
- The pages, their JS and the pictures they show live in `frontend/ui/` (not in `backend/src`): Python finds the
  folder through `ui_assets.UI` (`frontend/ui` in a checkout, `ui/` beside `src/` in the Electron bundle). A new GUI
  asset goes there, and `bundle-backend.py` copies the whole `frontend/ui` folder.
- `target_binding.js` holds the writes to the edit buffer (parameters, `setModel`, `setStereo` for `@stereo`): a new
  block edit goes through it rather than posting a raw ask.
- `workbench.py` / `focus_view.py` are the Python side that reads HX Edit's catalog and talks to the Floor;
  `nam_catalog.py`, `floor_*.py`, `nam_*.py` are the supporting modules.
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
  after the page's confirmation — a flash write). Captures, IR slots and `assign` are still notices. Model ids are HX
  Edit's `res/Helix.sym` table (its position is the id) plus the NAM blocks the firmware
  declares in its 0x4f reply. **HX Edit holds the same USB interface**: with it running, `--live` falls back to the demo
  session and `/api/live` says why (the page's banner shows it).
- Platform drivers are Python modules in `backend/src` (`sys.platform` / `os.name` decides): `start-hx-edit-nam.pyw`
  (Windows: Frida into HX Edit, the C# panes, `device_connection_watch.py`, `nam_sidebar.py`, `tone_browser.py`,
  `focus_view.py`, `dsp_meter.py`, `window_frame.py`), `start-hx-edit-nam-macos.py` (macOS: Frida Gadget into HX Edit,
  `tone_browser_macos.py`, `prepare_editor_macos.py`, `nam_inventory_macos.py`). The old Windows script app's
  `packaging/windows` launchers and its portable-ZIP packager are gone; the packaged app on both systems is
  `frontend/scripts/bundle-backend.py` + electron-builder (`build-macos.sh` / `build-windows.py`).
- In a checkout the Electron app runs `backend/src` live (`frontend/src/paths.js`); `frontend/vendor/backend` is
  gitignored build output from `frontend/scripts/bundle-backend.py`, only for the packaged app.

## Verified commands

Python: `.venv/bin/python` has `msgpack`, `pillow`, `numpy`, `pytest` (all of `requirements-dev.txt` except the audio
ones, which only the Floor features need).

```bash
# one suite, no module-name clashes (pyproject.toml pins testpaths): ~1138 passed, 10 known failures on this Mac (below)
.venv/bin/python -m pytest -q --tb=no
cd frontend && npm test                    # node --test: 42 pass
node --check <file.js>                     # page JS (the inline <script> of workbench.html / focus_view.html must be cut out first)
.venv/bin/python backend/src/workbench_demo.py --no-browser --port 8765    # / and /focus answer 200; needs no hardware
HX_EDIT_RES="/Applications/Line6/HX Edit.app/Contents/Resources" .venv/bin/python -m pytest \
    backend/tests/test_floor_capture_set_contract.py -q                    # the Floor-tool contract: needs HX Edit's res
```

Those 10 failures on this Mac are pre-existing, not yours: Windows-source tests (`test_reveal_polish.py` pins
`tone_browser.cs` / `tone_side.html`, `test_workbench_floor_send.py` pins the Windows launcher `start-hx-edit-nam.pyw`)
and older drift (`test_device_connection_watch.py`, `test_nam_modes.py`, `test_tone_import_pipeline.py`). Compare against
that baseline instead of chasing them, and say which failures you saw if you report the suite.

Building: `bash frontend/scripts/build-macos.sh` (dmg + zip) and `python frontend/scripts/build-windows.py` (NSIS
installer, run on Windows) both bundle the Python runtime, and are what `.github/workflows/build-macos.yml` and
`.github/workflows/build-windows.yml` run. `bundle-backend.py` copies `backend/src`, the converter, the host's
`platform/` folder and a uv Python runtime (macOS: bin/python3.13; Windows: python.exe + the libusb-package DLL), and
installs the runtime packages (Windows: msgpack, Pillow, pyusb, libusb-package). Rebuilding the Electron bundle starts by deleting managed files in `frontend/vendor/backend`
(`clean()` in `bundle-backend.py`), so `--skip-runtime` wipes a runtime earlier runs bundled.

This Mac has real HX Edit 3.82 data at `/Applications/Line6/HX Edit.app/Contents/Resources`
(`HelixModelDefs.bin`, `HX_ModelCatalog.bin`, `HelixControls.json`) for checks against the real catalog. Those msgpack
files use NUL-terminated keys: `focus_view._clean()` strips the trailing `\0`, `nam_catalog` reads raw `'\0'` keys.

## Contracts that bite

- **Most tests are source-text guards.** `backend/tests/test_workbench*.py`, `test_focus_view.py`,
  `test_target_binding.py`, `test_reveal_polish.py` and friends assert exact snippets inside `workbench.html`,
  `focus_view.js`, the C# sources, the PowerShell scripts. Editing those files means updating the matching assertions
  in the same change. They are the specification of the page/CLI wiring, so read them before rewriting a block they cover.
- **Tests never touch the player's data.** `backend/tests/conftest.py` points `LOCALAPPDATA` at a temp dir and clears
  `HX_EDIT_NAM_*` before importing the app modules (they compute their paths at import time). Keep new tests inside
  that isolation; nothing may read or write the real `~/Library/Application Support/HX Edit NAM` or `%LOCALAPPDATA%`.
- **GUI assets live in `frontend/ui/`; Python assets live next to the Python that reads them.** Python finds the pages
  and their pictures through `backend/src/ui_assets.py` (`ui_assets.UI`: `frontend/ui` in a checkout, `ui/` beside
  `src/` in the bundle). `ROOT`-relative folders inside `backend/src` are still looked up with `Path(__file__)`, so
  moving a Python module out of `src/` means fixing its asset lookups too. Native sources live in `platform/`.
- **No firmware, installers, keys or art in commits.** `*.dmg`, `*.pkg`, `*Setup*.zip`, `HX-Edit-Unbound-Setup*.exe`,
  `**/art/`, `**/settings.json`, `**/tone3000-publishable-key`, `frontend/node_modules/`, `frontend/vendor/` are
  gitignored (see `.gitignore`); big installers go to GitHub Releases.
- `.gitattributes` keeps LF on `*.sh`/`*.command`/`*.yml` and CRLF on `*.bat`/`*.cmd`/`*.ps1`/`*.iss` — don't let an
  editor flip line endings on those.
- **Offline by default.** The Workbench, the demo and the test suite run with no network and no Floor; the network is
  only for optional downloads (TONE3000 browsing/previews, Floor art packs, the NAM training engine, build tooling).
  Keep it that way: the catalog comes from HX Edit's local `res` folder.

## Finishing a change

1. Put platform-neutral Python in `backend/src` (one copy, no per-system duplicates); native sources and binaries in
   `frontend/platform/<system>`; Electron code in `frontend/src`; pages, their JS and pictures in `frontend/ui`.
   Refresh the doc that names the behaviour (`README.md`, `frontend/README.md`, `docs/*.md`).
2. Update the guard tests your edit broke, and add a test where the change is a behaviour (the demo/Electron tests
   are the cheap place to assert wiring; `backend/tests` is where the page and Floor contracts are pinned).
3. Run: `pytest` (expecting only the 10 baseline failures), `node --check` on the JS you touched, and
   `npm test` in `frontend/` when you touched `frontend/`. For a page change, load `/` and `/focus` from the demo
   server too.
4. Remove scratch files and `__pycache__`/`.pytest_cache` you created; review `git diff` (moved files show as renames
   when staged) — no stray leftovers, no new failures.
