# HX Edit Unbound on macOS

The macOS app is the Electron desktop app in [`frontend/`](../frontend/README.md): the **Workbench** editor in its own
window, with the app's own menus and file dialogs, the Python backend ([`backend/`](../backend/)) and a Python runtime
bundled inside it. Nothing else has to be installed except Line 6 HX Edit 3.82.

## Install

1. Install official **Line 6 HX Edit 3.82** in `/Applications/Line6/HX Edit.app`.
2. Take `HX-Edit-Unbound-<version>-mac-<arch>.dmg` (or `.zip`) from the **Releases** tab and drag **HX Edit Unbound** to
   Applications. On a build without a Developer ID, **Right-click &rarr; Open** the first time.
3. Start it from Applications or Spotlight.

The first launch looks for HX Edit 3.82's `res` folder by itself
(`/Applications/Line6/HX Edit.app/Contents/Resources`); if it is somewhere else the app asks once and remembers it.

### Build the app from a checkout

On the Mac whose architecture the app is for (Intel or Apple Silicon):

```bash
bash frontend/scripts/build-macos.sh
```

This bundles the backend with its own Python runtime and writes `frontend/dist/HX-Edit-Unbound-<version>-mac-<arch>.dmg`
and `.zip`: one app to drag to Applications, with no Python, browser or terminal needed. Needs Node 22+, npm, `uv` and
the Xcode command line tools; details and options are in [frontend/README.md](../frontend/README.md). The same build runs
in CI (`.github/workflows/build-macos.yml`).

## What works here

* **The Workbench** (Intel &amp; Apple Silicon): the editor in its own window, offline, over HX Edit 3.82's catalog —
  the four layouts, the block picker, the NAM library and captures, TONE3000 browsing and previews, Focus Mode (the
  **Editor | Focus** switch opens the Focus view and comes back), Level presets, the DSP meter and the Tuner.
  The app's menus do what the browser demo's banner did: import NAM captures and folders, Helix HLX/HLS/HLB files,
  preset JSON import/export, the TONE3000 Publishable Key.
* **The live Workbench over USB** — **close HX Edit first**: HX Edit holds the Helix's USB interface, and while it
  runs the app keeps its offline demo preset and the banner at the top says why. With HX Edit closed, the app opens
  the unit itself and the Workbench edits **the preset that is on the Floor**: the banner names the unit and the preset
  (`LIVE · Helix Floor · setlist 1 preset 1 · US Double Nrm`), the chain, the block names and every knob value come
  from the unit's edit buffer, and a change goes straight to the Floor's sound (the edit buffer; its stored presets
  change only when you Save them). What the live session does today: parameter values, bypass, Mono/Stereo versions,
  a block's model (amps,
  preamps, delays, reverbs), adding a block to an empty place, removing and moving a block, the tempo, snapshots
  (recall, a snapshot's own values and bypass, its name), the routing ends (each path's input and output, the split's
  type, the split's and the mixer's place, lane B's own input or output), loading a stored preset, undo and redo, and
  **File &rarr; Reload From Helix Floor** to take the unit's preset again. The banner's 5-second `/api/live` poll also
  takes the unit's state again when a preset is switched or a knob turned on the Floor itself. **Saving** writes the
  edit buffer to the preset's stored slot on the Floor (the Save button or Ctrl+S, after a confirmation — that is a
  flash write, and Undo does not take it back). Still offline-only (they answer with a notice): captures and IR slots
  (the live Workbench lists none — the unit's IR store is not read yet). Apart from an explicit Save, nothing is
  written to the Floor's stored presets, and HX Edit and the app cannot use the USB link at the same time.
* **File &rarr; Live HX Edit NAM…** (Apple Silicon, `arm64`, only): starts `backend/src/start-hx-edit-nam-macos.py`
  with the app's bundled runtime — a private copy of HX Edit 3.82 with Frida Gadget and the TONE3000 pane
  (`tone_card.html` / `tone_side.html`), exactly what the old `start-macos.sh --hx-edit` did. It needs the pieces
  `frontend/scripts/bundle-backend.py` builds (`gadget.dylib`, `tone-browser-macos.dylib`); the menu item is disabled
  with the reason shown where they are missing.
* **Workbench &rarr; TONE3000 Publishable Key…** saves the key to
  `~/Library/Application Support/HX Edit NAM/tone3000-publishable-key` (the file `tone_preview.py` reads) or removes it.
  Only `t3k_pub_…` keys are accepted, and a saved key is never shown again.
* **The legacy Windows-only overlays** — the C# WinForms / WebView2 helpers (`frontend/platform/windows/`, compiled
  into `NamLibrary.exe`, `FocusView.exe`) and `backend/src/start-hx-edit-nam.pyw` — do not run on macOS. They belong
  to the old script-based Windows app; Windows now runs this Electron app ([README-WINDOWS.md](README-WINDOWS.md)).

## Where things are kept

* `~/Library/Application Support/HX Edit Unbound/` — the app's own `desktop.json` (saved `res` folder) and
  `logs/desktop.log` (backend output).
* `~/Library/Application Support/HX Edit NAM/` — the Python side's data (settings, library, TONE3000 key).

## Manuals

* [`guide/HX-Edit-Unbound-Manual-macOS-EN.pdf`](guide/HX-Edit-Unbound-Manual-macOS-EN.pdf) (English)
* [`guide/HX-Edit-Unbound-Manual-macOS-FR.pdf`](guide/HX-Edit-Unbound-Manual-macOS-FR.pdf) (French)

The manuals were written for the earlier script-based macOS installer; where they name `setup-macos.sh` or
`start-macos.sh`, the desktop app above is the replacement.
