# AGENTS.md

HX Edit Unbound: the **Workbench** editor and companions (NAM capture library, TONE3000, Focus Mode, Levels, Tuner)
built over Line 6's HX Edit 3.82 and a Helix Floor running [HX Unbound Floor](https://github.com/Suddl3/hx-unbound-floor)
firmware. Two mirrored install trees (`macos/`, `windows/`) and an Electron desktop app (`electron/`) that wraps the
macOS tree. Player-facing docs: `README.md`, `macos/README-MACOS.md`, `windows/README.md`, `electron/README.md`.
The Floor is optional to work on this repo: the in-memory demo and the test suites run without any hardware.

## Where code lives

| Path | What it is |
|---|---|
| `macos/src`, `windows/src` | the app: Python backend + plain JS/HTML pages, and on Windows the C# pieces (`tone_browser.cs`, `NamLibrary.cs`, `HX-Edit-Unbound-Launcher.cs`). |
| `windows/tests` | the main pytest suite (1065 pass on this Mac, see below); node probes (`*_probe.cjs`) are called from it, so Node must be on PATH. |
| `macos/tests` | small: the demo server and the two pages (16 tests). |
| `electron/` | main/preload/`bridge.js`/`library.js`/`paths.js`/`menu.js`/`live.js`, node tests in `test/`, build scripts in `scripts/`. |
| `windows/docs`, `macos/docs` | manuals (EN/FR PDF+HTML) and the design notes the READMEs link to. |

**The two `src` trees are one source.** Every shared file is byte-identical in `macos/src` and `windows/src`
(~700 files today): change both copies in the same edit. Only these differ on purpose: `workbench_demo.py` (macOS copy
is the English one, with the `embedded` Electron mode; the Windows copy is French and has no `embedded` mode),
`start-hx-edit-nam-macos.py` / `start-hx-edit-nam.pyw`, `HX-Edit-Unbound-Launcher.cs`, `device_connection_watch.py`,
`tone_browser.cs` / `tone_browser_macos.m`, `tone_preview.py`, `tone_card.html`, `tone_side.html`. (`windows/src` has a
few extras of its own, e.g. `NamLibrary.exe`, `abort_probe.js`; nothing there is needed on macOS.)

## How the app fits together

- Two pages speak the same protocol: `workbench.html` (the editor) and `focus_view.html` (Focus Mode / Focus view).
  The page posts `{name, value}` asks (`select`, `set`, `model`, `add`, `capture`, `snapshot`, `preset`, `undo`,
  `redo`, `menu`, `exit`, …) and receives `{type, …}` messages (`catalog`, `state`, `dsp`, `notice`, …).
  Shared page code: `workbench_layout.js`, `pane_controls.js`, `target_binding.js`, `focus_view.js`, `floor_packs.js`.
- `target_binding.js` holds the writes to the edit buffer (parameters, `setModel`, `setStereo` for `@stereo`): a new
  block edit goes through it rather than posting a raw ask.
- `workbench.py` / `focus_view.py` are the Python side that reads HX Edit's catalog and talks to the Floor;
  `nam_catalog.py`, `floor_*.py`, `nam_*.py` are the supporting modules.
- On Windows the host is HX Edit's own WebView2 pane and the C# launcher (`HX-Edit-Unbound-Launcher.cs`,
  `tone_browser.cs`). On macOS the Live HX Edit NAM session is Frida-based (`start-hx-edit-nam-macos.py`).
- `workbench_demo.py` serves the whole app over HTTP with an in-memory preset, no Floor and no HX Edit running:
  pages at `/` and `/focus`, JSON API under `/api/` (`/api/boot`, `/api/action`, `/api/preset`). The Electron app runs
  `workbench_demo.py --electron` and its `src/preload.js` + `src/bridge.js` play the `window.chrome.webview` host.
- In a checkout the Electron app runs `macos/src` live (`electron/src/paths.js`); `electron/vendor/backend` is
  gitignored build output from `electron/scripts/bundle-backend.py`, only for the packaged app.

## Verified commands

Python: `.venv/bin/python` has `msgpack`, `pillow`, `pytest` (no `numpy` here, though `requirements-dev.txt` lists it).

```bash
# the suites must run separately: both contain a test_workbench_demo.py, and pytest refuses the duplicate basename
.venv/bin/python -m pytest macos/tests -q                                  # 16 passed
.venv/bin/python -m pytest windows/tests -q --tb=no \
    --ignore=windows/tests/test_nam_level.py --ignore=windows/tests/test_optimize_ab.py   # 1065 passed, 13 failed
cd electron && npm test                                                     # node --test, 42 pass
node --check <file.js>                    # page JS (the inline <script> of workbench.html / focus_view.html must be cut out first)
.venv/bin/python macos/src/workbench_demo.py --no-browser --port 8765    # / and /focus answer 200; needs no hardware
```

Those 13 failures on this Mac are pre-existing, not yours: some are Windows-source tests (pinning
`HX-Edit-Unbound.iss`, `tone_browser.cs` / `tone_side.html`, the Windows launcher `start-hx-edit-nam.pyw`), the rest
ordinary drift in the Windows suite (`test_nam_modes.py`, `test_device_connection_watch.py`,
`test_tone_import_pipeline.py`, `test_workbench.py::LevelsTests`, which needs numpy). `test_nam_level.py` and
`test_optimize_ab.py` do not even import without `numpy`. Compare against that baseline instead of chasing them, and
say which failures you saw if you report the suite.

Building: `bash electron/scripts/build-macos.sh` (dmg + zip, bundles the Python runtime) is what
`.github/workflows/build-macos.yml` runs; `windows/build-inno.ps1` builds the Windows installer; CI also runs
`npm test` in `electron/`. Rebuilding the backend bundle starts by deleting managed files in
`electron/vendor/backend` (`clean()` in `bundle-backend.py`), so `--skip-runtime` wipes a runtime earlier runs bundled.

This Mac has real HX Edit 3.82 data at `/Applications/Line6/HX Edit.app/Contents/Resources`
(`HelixModelDefs.bin`, `HX_ModelCatalog.bin`, `HelixControls.json`) for checks against the real catalog. Those msgpack
files use NUL-terminated keys: `focus_view._clean()` strips the trailing `\0`, `nam_catalog` reads raw `'\0'` keys.

## Contracts that bite

- **Most tests are source-text guards.** `windows/tests/test_workbench*.py`, `test_focus_view.py`,
  `test_target_binding.py`, `test_reveal_polish.py` and friends assert exact snippets inside `workbench.html`,
  `focus_view.js`, `*.cs`, `*.ps1`. Editing those files means updating the matching assertions in the same change.
  They are the specification of the page/CLI wiring, so read them before rewriting a block they cover.
- **Tests never touch the player's data.** Both `conftest.py` point `LOCALAPPDATA` at a temp dir and clear
  `HX_EDIT_NAM_*` before importing the app modules (they compute their paths at import time). Keep new tests inside
  that isolation; nothing may read or write the real `~/Library/Application Support/HX Edit NAM` or `%LOCALAPPDATA%`.
- **No firmware, installers, keys or art in commits.** `*.dmg`, `*.pkg`, `*Setup*.zip`, `HX-Edit-Unbound-Setup*.exe`,
  `**/art/`, `**/settings.json`, `**/tone3000-publishable-key`, `electron/node_modules/`, `electron/vendor/` are
  gitignored (see `.gitignore`); big installers go to GitHub Releases.
- `.gitattributes` keeps LF on `*.sh`/`*.command`/`*.yml` and CRLF on `*.bat`/`*.cmd`/`*.ps1`/`*.iss` — don't let an
  editor flip line endings on those.
- **Offline by default.** The Workbench, the demo and both test suites run with no network and no Floor; the network
  is only for optional downloads (TONE3000 browsing/previews, Floor art packs, the NAM training engine, build
  tooling). Keep it that way: the catalog comes from HX Edit's local `res` folder.

## Finishing a change

1. Mirror every shared edit into both `macos/src` and `windows/src` (the demo's behaviour goes into both copies, each
   in its own language), and refresh any doc that names the behaviour (`README.md`, `electron/README.md`,
   `macos/README-MACOS.md`, `windows/README.md`).
2. Update the guard tests your edit broke, and add a test where the change is a behaviour (the demo/Electron tests
   are the cheap place to assert wiring; `windows/tests` is where the page and Floor contracts are pinned).
3. Run: `pytest macos/tests`, the touched `windows/tests` modules (at least the full suite with the two numpy
   ignores above, expecting only the 13 baseline failures), `node --check` on the JS you touched, and `npm test` in
   `electron/` when you touched `electron/`. For a page change, load `/` and `/focus` from the demo server too.
4. Remove scratch files and `__pycache__`/`.pytest_cache` you created; review `git diff` — mirrored trees, no stray
   leftovers, no new failures.
