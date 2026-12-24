# HX Edit Unbound &mdash; Standalone macOS Installer

This folder holds the macOS installers and scripts. It is **100% standalone** once packaged (the packagers below
gather the app from `../../backend/`, the desktop app from `../../frontend/` and the tools from the repository root).

## Contents

* `Installer HX Edit Unbound.command`: Double-clickable interactive macOS installer (English / French).
* `Desinstaller HX Edit Unbound.command`: Double-clickable macOS uninstaller (keeps `~/Library/Application Support/HX Edit NAM`).
* `setup-macos.sh`, `start-macos.sh`, `demo-workbench-macos.sh`, `install-nam-training-macos.sh`, `uninstall-macos.sh`, `build-macos-dmg.sh`: the core scripts (installed builds keep them in a `macos/` folder).
* `docs/guide/HX-Edit-Unbound-Manual-macOS-EN.pdf`: Complete macOS manual in English (setup, usage, compatibility matrix &amp; limitations).
* `docs/guide/HX-Edit-Unbound-Manual-macOS-FR.pdf`: Complete macOS manual in French (FR).
* `build-installer-mac.ps1`: Windows PowerShell packager to build `dist\HX-Edit-Unbound-Setup-macOS.zip` (preserving `LF` endings and POSIX `0755` permissions).
* `../../frontend/`: **the desktop app** (Electron): the Workbench in its own window with the app's own menus and file dialogs, the Python backend (`../../backend/`) and its runtime bundled inside, and the live HX Edit NAM session on Apple Silicon. See [frontend/README.md](../../frontend/README.md). It runs beside these scripts: `start-macos.sh --electron` opens the installed app (or starts it from a checkout).

## Installing on macOS

1. Extract `HX-Edit-Unbound-Setup-macOS.zip` on your Mac (or copy this folder over).
2. **Right-click &rarr; Open** on **`Installer HX Edit Unbound.command`** (or run `bash setup-macos.sh` in Terminal, or `bash packaging/macos/setup-macos.sh` from a checkout).
3. Choose language (`Français` / `English`), Desktop alias preference, and optional modules (NAM Training engine, Art pack, TONE3000 Publishable Key).
4. Launch **`HX Edit Unbound.app`** from `~/Applications` (or Spotlight).

### Building a native `.dmg` and `.pkg` on Mac

On macOS (or via the root `.github/workflows/build-macos.yml` workflow on `macos-14`), run:

```bash
bash packaging/macos/build-macos-dmg.sh 1.1.0
```

This creates `HX-Edit-Unbound-Setup-1.1.0-macOS.pkg` and `HX-Edit-Unbound-Setup-1.1.0-macOS.dmg` in `dist/` at the repository root (or beside these scripts in an unpacked installer).

### Building the desktop app (Electron)

From a checkout, on the Mac whose architecture the app is for (Intel or Apple Silicon):

```bash
bash frontend/scripts/build-macos.sh
```

This bundles the backend with its own Python runtime and writes `frontend/dist/HX-Edit-Unbound-<version>-mac-<arch>.dmg`
and `.zip`: one app to drag to Applications, with no Python, browser or terminal needed. Needs Node 22+, npm, `uv` and
the Xcode command line tools; details, options and the Windows notes are in [frontend/README.md](../../frontend/README.md).

## Compatibility on macOS

* **Desktop app (`frontend/`, Intel &amp; Apple Silicon):** the Workbench in its own window, offline and in-memory, with a bundled Python runtime; the app's own menus replace the browser demo's banner (import NAM captures and folders, Helix HLX/HLS/HLB files, preset JSON import/export, Tuner, TONE3000 key). **Editor | Focus** opens the Focus view (Focus Mode's page, the same session) and its **Editor** button comes back. The live HX Edit NAM session is offered on Apple Silicon.
* **Offline Workbench (`--demo`, Intel &amp; Apple Silicon):** Works across all Macs with official **Line 6 HX Edit 3.82** installed in `/Applications/Line6/HX Edit.app`.
* **Patched USB `HX Edit NAM` mode (`backend/src/start-hx-edit-nam-macos.py` &amp; `backend/src/build-macos.py`):** **Apple Silicon (`arm64`) only**; injects Frida Gadget + WebKit TONE3000 into a local copy of `HX Edit.app`, including the **TONE3000 key** manager button (`tone_card.html` / `tone_side.html`) and `start-macos.sh --tone-key` storing the publishable key in `~/Library/Application Support/HX Edit NAM/tone3000-publishable-key`.
* **Windows-only overlays:** C# WinForms / WebView2 (`backend/platform/windows/`, compiled into `NamLibrary.exe`, `FocusView.exe`; `backend/src/start-hx-edit-nam.pyw`) only run on Windows.
