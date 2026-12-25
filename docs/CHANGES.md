# Modifications — pyusb in the checkout requirements

- Added the bundled runtime's live-USB packages to `backend/requirements-dev.txt`: `pyusb==1.3.1` on every platform
  and `libusb-package==1.0.30.1` on Windows.
- This is why `npm start` reported "live session unavailable: pyusb is not installed in this Python runtime" after
  the vendor bundle was removed: the checkout `.venv` became the Python the app used, and it had no pyusb.
- A guard test keeps the development requirements in step with the bundler's USB package pins.

# Modifications — the app follows preset changes made on the Floor

- `floor_live.LiveSession.device_status()` now reports when its 5-second poll adopted a unit-side change (a preset
  switch, a knob move, or another edit made on the Helix). `/api/live` passes that `changed` flag to the page.
- The live banner then fetches `/api/boot` and feeds the fresh messages to the current Workbench or Focus view
  receiver, so the displayed preset, chain and values follow the Floor instead of only updating the banner text.
- The banner falls back to a page reload if no receiver is available or the state fetch fails.

# Modifications — generated backend bundle lives in frontend/build

- Removed the stale, ignored `frontend/vendor/` build output.
- `frontend/scripts/bundle-backend.py` now defaults to `frontend/build/backend`; `frontend/src/paths.js`,
  `frontend/package.json` `extraResources`, the platform build scripts, tests and docs use the same path.
- `.gitignore` ignores `frontend/build/backend/` while keeping the tracked app icons in `frontend/build/`.

# Modifications — converter files live in backend/lib

- Moved the 9 converter files from top-level `lib/` to `backend/lib/`; there is no top-level `lib/` now.
- `bundle-backend.py` reads them from `backend/lib/` and still stages them as `vendor/backend/lib/`; converter lookups
  in `workbench_demo.py`, `floor_store.py`, tests and the training fit folder (`backend/lib/helix-lt-nam-fit/`,
  gitignored) use the new path.

# Modifications — trim lib to the 9 bundled converter files

- `lib/` is flattened: `nam2ir.py`, `hx_ctl.py`, `hx_dfu_reboot.py`, `nam_lite.py`, `nam_pack.py`, `sasm.py`,
  `ssim.py`, `recips_table.json` and `LICENSE` now sit directly in `lib/`.
- Removed the rest of the two upstream checkouts (`lib/helix-lt-nam` and `lib/hx-unbound-floor`): docs, tests, web
  UIs, firmware research, unused tools.
- `bundle-backend.py` copies the 9 files directly to `vendor/backend/lib` (no `helix-lt-nam/` subfolder, no
  `UPSTREAM.txt`) and `--firmware-checkout` is gone.
- Converter path lookups, `contains_a2_lite`, the training-tools fit-folder/fitter paths and tests now use `lib/nam2ir.py`;
  `nam2ir.py`'s sharc import path follows the flattening.

# Modifications — tag-triggered releases

- `.github/workflows/release.yml` (new): pushing a `v*` tag runs it. It calls the macOS and Windows build workflows,
  downloads the two artifacts, and publishes a GitHub Release with one `.dmg` (macOS) and one `.exe` (Windows)
  attached. Only the publish job gets `contents: write`.
- `.github/workflows/build-macos.yml` / `build-windows.yml` are now `workflow_call` reusable (manual `workflow_dispatch`
  stays); they no longer also run separately on tag pushes.
- The macOS build makes only the `.dmg` (no `.zip`); `nsis.differentialPackage` is false, so Windows produces only the
  installer `.exe` (no `.blockmap`). Workflow uploads and the release contain exactly those two files.
- `backend/tests/test_release_workflow.py` guards the tag trigger, both reusable builds and the published assets.

# Modifications — standalone Electron app (platform layer removed)

- Removed the native platform layer: `frontend/platform/` (the Windows C#/WinForms/WebView2 helpers, `NamLibrary.exe`, the
  launchers, the macOS ObjC dylib and the Frida injection scripts) is deleted.
- Removed the legacy HX Edit integrations with it: `start-hx-edit-nam.pyw`, `start-hx-edit-nam-macos.py` and the native
  pane/browser drivers (`focus_view.FocusView`, `workbench.WorkbenchView`, `tone_browser*`, `tone_preview`, `nam_sidebar`,
  `dsp_meter`, `window_frame`, `device_connection_watch`, `navigation_host`, `nav_resources`, `prepare_editor_macos`,
  `nam_inventory_macos`). The **File → Live HX Edit NAM…** menu item and its launcher gates are gone; the Workbench is
  the one UI on macOS and Windows.
- `ui_assets.py` now resolves only `UI` (no `PLATFORM`); `bundle-backend.py` no longer copies a platform folder, builds
  the Frida Gadget/TONE3000 dylib, installs frida, or accepts `--skip-live`.
- Removed the tests for the retired native stack and its now-obsolete assertions. The standalone Workbench, live USB
  session, NAM library and page tests remain.
- Docs/README/AGENTS describe the standalone app; no HX Edit launch/injection path is documented.

# Modifications — the GUI lives in frontend

- All GUI files moved from `backend/src` to `frontend/ui`: the five HTML pages, the 18 page JS files, their images
  (`helix_model_icons/`, `focus_backgrounds/`, `nam_capture_icons/`, `nam_category_icons/`, `nav_images/`) and
  `real_names.csv`. The native GUI helpers moved from `backend/platform` to `frontend/platform`. `backend/src` now
  holds Python only.
- `backend/src/ui_assets.py` (new) is the one place Python finds them: `UI` is `frontend/ui` in a checkout and `ui/`
  beside `src/` in the Electron bundle (same layout as platform/lib). `focus_view.py`, `nam_catalog.py`,
  `nam_library.py`, `tone_preview.py`, `capture_icons.py`, `nav_resources.py`, `floor_store.py`, `floor_send.py`,
  `workbench_demo.py`, `start-hx-edit-nam.pyw` and the asset-making scripts read/serve through it; no behaviour changes.
- `frontend/scripts/bundle-backend.py` copies `frontend/ui` to `vendor/backend/ui` (and `clean` manages it), so the
  packaged backend has the pages beside `src/`.
- Tests and Node probes point their page reads at the new folder (via their own `UI` base), and the docs/AGENTS layout
  and frontend README name it.

# Modifications — save the live preset

- `backend/src/floor_usb.py` — `Editor.save_preset(setlist, preset, name)`: the `0x47` SAVE_PRESET request
  `{107: setlist, 108: preset, 109: name + NUL}` on the editor service, then the ~750 ms settle a flash write needs
  (the unit replies at once and commits a moment later).
- `backend/src/floor_live.py` — `save` now calls it and clears `modified`: the edit buffer is written to the loaded
  preset's stored slot. It only runs with the page's confirmation flag (`{confirm: true}`); nothing is sent without it.
- `frontend/ui/workbench.html` — the Save button, the Presets view's Save and Ctrl+S go through `confirmSavePreset`:
  a confirmation saying the write goes to the Floor's stored copy (flash) and Undo does not take it back. "Save, then
  load" already asks its own question. `ask('save', {confirm: true})` is the one save ask.
- tests: the 0x47 request + settle (fake USB unit), unconfirmed save sends nothing, a confirmed save stores the
  slot/name and clears modified, a refused save leaves the edits unsaved, and the page confirmation (Cancel = no
  save, Save to Floor = one save).

# Modifications — Windows runs the Electron app

- `frontend/scripts/bundle-backend.py` — the Windows build: uv's Windows Python (python.exe, python313.dll, DLLs/, Lib/)
  is the bundled runtime; the app's Windows packages are msgpack, Pillow, pyusb and libusb-package (no Frida); the
  host's `platform/` folder is copied (frontend/platform/windows on Windows, frontend/platform/macos on macOS).
- `frontend/scripts/build-windows.py` (new) — builds the Windows desktop app: bundles `vendor/backend`, then
  electron-builder writes the NSIS installer `frontend/dist/HX-Edit-Unbound-<version>-win-x64.exe`. `npm run dist:win`
  runs it. `.github/workflows/build-windows.yml` runs the same build in CI.
- `backend/src/floor_usb.py` — on Windows the live Workbench's libusb is the DLL `libusb_package` brings (the Mac still
  uses HX Edit's `libusb-1.0.0.dylib`); without it the live session falls back to the demo.
- `frontend/package.json` — `dist:win` runs `scripts/build-windows.py` (bundles the runtime first).
- `packaging/windows/` is gone, and with it the old script-based Windows app's launchers. The old portable-ZIP packager
  (`backend/src/build-windows.py`) is retired too: Windows uses the same Electron app and installer as macOS.
- `docs/README-WINDOWS.md`, `README.md`, `frontend/README.md`, `AGENTS.md` — the Windows app is the Electron app and its
  NSIS installer; the old script-based setup notes are marked legacy.

# Modifications — live Workbench over USB

- `backend/src/floor_usb.py` (new) — the Helix's USB link and its editor service without HX Edit: the MessagePort
  streams (SYN/DATA/WIN/heartbeat on the editor, librarian and notify ports), the select-service handshake, commands
  0x14/0x15/0x16/0x17, the librarian preset list and the HX Unbound identify query 0x4f, over interface 0 with pyusb and
  HX Edit's own `libusb-1.0.0.dylib`. Names the two Helix products it can read (Helix Floor 0x4248, Helix LT 0x424A)
  and reports a busy interface (HX Edit running) as "close HX Edit".
- `backend/src/helix_blob.py` (new) — the unit's "l6-helix" edit-buffer blob: decode/encode with the offset table (an
  untouched section is copied byte for byte, so a unit-made blob round trips exactly), the two DSP grids of twenty
  entries, block model/kind/enabled/values, new blocks with the unit's own shape (the delay/reverb short count), the
  snapshots' names and the tempo, and the snapshot data: the current snapshot, each snapshot's value rows and its
  block on/off rows (section 4's parameter records point at them), recalling a snapshot into the grid, renaming one.
- `backend/src/floor_live.py` (new) — `LiveSession`: the Workbench's session over USB. Builds the page's state from the
  edit buffer (blocks, routes, split and mixer, values, snapshots, tempo, the setlist's preset names) and writes the
  page's asks back with 0x15: parameter values, `@enabled`, `@trails`, `@stereo` (the Mono/Stereo model id), a block's
  model, add/remove/move, tempo, loading a stored preset, undo/redo (the previous blobs), reload. Model ids come from
  `res/Helix.sym` (its position is the id) with the NAM blocks the firmware's 0x4f reply declares. Snapshots recall,
  per-snapshot value and bypass edits and renames; the routing ends: each path's input/output route word, lane B's own
  input or output (the split's and mixer's on flag), the split's type, and the split's/mixer's place. The live banner
  names the unit (Helix Floor or Helix LT). The 5-second `/api/live` status poll re-reads 0x17/0x16 and adopts a preset
  switched or a knob turned on the Floor itself (and the unit's own reading after our writes); the live session lists
  no demo captures or IRs yet. A heartbeat thread keeps the unit's streams alive between asks (the unit drops them
  after ~4 s without a heartbeat; all port I/O now takes a lock shared with the page's requests).
- `backend/src/workbench_demo.py` — `--live` serves the live session instead of the demo preset (falling back to the
  demo when no unit answers, with the reason in `server.live_error`), serves the page with its own words and a live
  banner instead of the demo's, and adds `/api/live` for the banner.
- `frontend/src/main.js`, `frontend/src/menu.js` — the app starts the backend with `--live`, and **File → Reload From
  Helix Floor** posts the live session's `reload`.
- `backend/src/build-windows.py` — packs the three new modules.
- `frontend/ui/workbench.html` — a block's status line ends with its mono / stereo version: `Reverb · on · stereo`
  (by the `@stereo` switch when the model has both versions; a stereo-only model is stereo, the rest mono; the ends,
  the split and the mixer have no version). Also the live `preset` ask now takes the presets list's number and the
  top bar's `previous` / `next` arrows as well as `{setlist, number}`.

# Modifications Windows

- `windows/src/start-hx-edit-nam.pyw` — ajoute une seconde tentative de lecture initiale du Floor après une courte pause lors d'un échec transitoire, et limite à environ 18 secondes la phase de lecture/application au démarrage. Ajoute également l'écran de gestion de la clé TONE3000 : saisie masquée, validation du format, sauvegarde ou suppression dans le fichier utilisateur. La variable `T3K_PUBLISHABLE_KEY` garde la priorité ; la valeur saisie n'est pas journalisée.
- `windows/src/device_connection_watch.py` — réessaie une fois l'enregistrement des notifications PnP, après une pause ; utilise le contrôle de présence à faible fréquence (15 secondes) lorsque celui-ci est disponible, en complément du suivi des notifications.
- `windows/src/tone_preview.py` — lit et valide la clé publiable depuis l'environnement ou le fichier utilisateur, et informe l'utilisateur de la marche à suivre si aucune clé valide n'est disponible. Aucune clé par défaut n'est intégrée.
- `windows/src/workbench.html` — ajoute l'entrée de menu permettant de gérer la clé TONE3000.
- `windows/src/workbench.py` — autorise la transmission de l'action de menu de gestion de clé à l'application.
