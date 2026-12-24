# HX Edit Unbound on Windows

The Windows app is the same Electron desktop app as the macOS one: the **Workbench** editor in its own window, with
the app's menus and file dialogs, the Python backend beside it and its own Python runtime. Nothing else is needed
except Line 6 HX Edit 3.82.

## Install

1. Install official **Line 6 HX Edit 3.82** (with its Line 6 USB driver) in its usual folder
   (`C:\Program Files (x86)\Line6\HX Edit`).
2. Take `HX-Edit-Unbound-<version>-win-x64.exe` (the NSIS installer) from the **Releases** tab and run it. A build
   without a code-signing certificate may show Windows' "protected your PC" prompt: **More info → Run anyway**.
3. Start **HX Edit Unbound** from the Start menu.

The first launch looks for HX Edit 3.82's `res` folder by itself (`C:\Program Files (x86)\Line6\HX Edit\res` or
`%ProgramFiles%\Line6\HX Edit\res`); if it is somewhere else the app asks once and remembers it.

### Build the app from a checkout

On Windows x64 with Node.js 22+, npm, uv and Python 3.10+ (which runs the bundler):

```powershell
cd frontend
npm install
npm run dist:win
```

This bundles the backend with its own Windows Python runtime and writes
`frontend\dist\HX-Edit-Unbound-<version>-win-x64.exe`. `bundle-backend.py --skip-runtime` still exists for a build
that uses a Python already on the machine. Details and options are in [frontend/README.md](../frontend/README.md).
The same build runs in CI (`.github/workflows/build-windows.yml`).

## What works here

* **The Workbench**: the editor in its own window, offline, over HX Edit 3.82's catalog — the four layouts, the block
  picker, the NAM library and captures, TONE3000 browsing and previews, Focus Mode (the **Editor | Focus** switch
  opens the Focus view and comes back), Level presets, the DSP meter and the Tuner. The app's menus import NAM
  captures and folders, Helix HLX/HLS/HLB files and preset JSON, and manage the TONE3000 Publishable Key.
* **The live Workbench over USB** — **close HX Edit first**: HX Edit holds the Helix's USB interface, and while it
  runs the app keeps its offline demo preset and the banner at the top says why. With HX Edit closed, the app opens
  the unit itself and the Workbench edits **the preset that is on the Floor**: the banner names the unit and the
  preset (`LIVE · Helix Floor · setlist 1 preset 1 · US Double Nrm`), the chain, the block names and every knob value
  come from the unit's edit buffer, and a change goes straight to the Floor's sound (the edit buffer; its stored presets
  change only when you Save them). The live session does parameter values, bypass, Mono/Stereo versions, a block's
  model, add/remove/move, tempo, snapshots, the routing ends, preset loading, undo/redo, **File → Reload From Helix
  Floor**, and **Save** (the Save button or Ctrl+S, after a confirmation: a flash write to the preset's stored slot;
  Undo does not take it back). With HX Edit running or no Helix on USB the banner says why. It uses the bundled
  `pyusb` and the `libusb-package` DLL.
* **Workbench → TONE3000 Publishable Key…** saves the key to
  `%LOCALAPPDATA%\HX Edit NAM\tone3000-publishable-key` (the file `tone_preview.py` reads) or removes it. Only
  `t3k_pub_…` keys are accepted, and a saved key is never shown again.
* **File → Live HX Edit NAM…** is Apple Silicon macOS only and stays disabled on Windows; the Windows app is the
  Electron Workbench. The old script-based Windows installer (`setup.ps1` / `start.ps1` in `packaging\windows`) is
  gone: Electron replaced it. Its older setup notes (`FLOOR-SETUP.md`, the EN/FR manuals) describe that previous
  script-based app.

## Where things are kept

* `%APPDATA%\HX Edit Unbound\` — the app's own `desktop.json` (saved `res` folder) and `logs\desktop.log`.
* `%LOCALAPPDATA%\HX Edit NAM\` — the Python side's data (settings, library, TONE3000 key), the same folder the old
  script-based app used.

## More

* [What's new](CHANGES.md)
* [Workflow and test status](FLOOR-WORKFLOW.md)
* [Product vision and roadmap](PRODUCT-VISION.md)
* [Frontend: the Electron app and its builds](../frontend/README.md)
* [Setup notes for the previous script-based Windows app](FLOOR-SETUP.md) (kept for reference)
