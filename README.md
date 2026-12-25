<p align="center">
  <img src="docs/screenshots/hx-edit-unbound-icon.png" alt="HX Edit Unbound" width="96">
</p>

<h1 align="center">Line 6 HX Edit Unbound 1.1 &mdash; Windows &amp; macOS</h1>

<p align="center">
  A standalone <b>Workbench</b> editor for the Line 6 Helix Floor, with the NAM capture library, Focus view, DSP meter
  and built-in Tuner. One <b>Electron app</b> and one <b>Python backend</b> for <b>macOS</b> and <b>Windows</b>, with
  the Python runtime and backend bundled into each installer.
</p>

<p align="center">
  Built for a Helix Floor running <a href="https://github.com/Suddl3/hx-unbound-floor">HX Unbound Floor</a> firmware.
  Line 6's stock <b>HX Edit 3.82</b> supplies the local model catalog; HX Edit Unbound does not launch or inject into it.
  Part of the <a href="https://github.com/Suddl3/hx-unbound">HX Unbound</a> community.<br>
  <a href="https://suddl3.github.io/hx-unbound-floor/floor-web/">Open the firmware builder</a> (Chrome or Edge, on a computer).
</p>

> **Warning:** Unofficial and experimental. Not affiliated with, endorsed by or supported by Line 6 or Yamaha Guitar Group. Installing modified firmware is at your own risk and may void your warranty. No firmware is distributed here, and a built file must never be shared. Rehearse the [recovery](https://github.com/Suddl3/hx-unbound-floor/blob/main/helix-floor/README.md#install-and-recovery) before you install anything.

> **Current status — standalone desktop app:** The Electron Workbench is the only UI on macOS and Windows. The old
> script launchers, native C#/ObjC helpers and HX Edit injection are gone. With no Helix on USB the app opens an
> in-memory demo preset; with HX Edit closed and a Helix on USB it opens the unit's preset, edits the edit buffer, and
> **Save** writes that preset to the Floor's stored slot after an explicit confirmation (a flash write). While HX Edit
> is running it holds the USB interface, so the app falls back to the demo and its banner says why.

<p align="center">
  <img src="docs/screenshots/picker-showcase.png" alt="HX Edit Unbound Workbench with Built-in Tuner" width="900">
</p>

<p align="center">
  <em>Built-in functional Tuner in the top bar (listening on Line 6 Helix USB audio input)</em>
  <img src="docs/screenshots/tuner-preview.png" alt="Built-in Functional Tuner" width="376"><br>
</p>

<p align="center">
  <em>The TONE3000 Publishable Key stays in the app's Workbench menu, and a saved key is never shown again</em>
  <img src="docs/screenshots/tone3000-menu-key.jpg" alt="Menu Functional Tone3000 Api Key" width="900"><br>
  <img src="docs/screenshots/tone3000-key.jpg" alt="Check API Key" width="900"><br>
</p>
  
---

## Repository Structure

| Folder | What it is | Main Contents |
|---|---|---|
| [`frontend/`](frontend/) | **The Electron app** (macOS and Windows) | `src/` (main process, preload, the page's host, menus, library, TONE3000 key window), `ui/` (the pages, JS and pictures), its node tests, `scripts/bundle-backend.py` and the macOS / Windows packagers. |
| [`backend/`](backend/) | **The Python backend** (one copy, both systems) | `src/` (the Python modules only), `tests/`, `requirements-dev.txt`, `requirements-train.txt`. The GUI pages live in [`frontend/ui/`](frontend/ui/). |
| [`docs/`](docs/) | **Documentation** | The EN &amp; FR manuals (`guide/`, PDF + HTML), `CHANGES.md`, the design notes (`FLOOR-SETUP.md`, `FLOOR-WORKFLOW.md`, `PRODUCT-VISION.md`, `OPTIMIZE-AB.md`), the platform guides (`README-WINDOWS.md`, `README-MACOS.md`) and `screenshots/` (39 screenshots + app icon). |
| `backend/lib/` | **NAM converter (bundled)** | 9 files directly in this folder: `nam2ir.py`, `hx_ctl.py`, `hx_dfu_reboot.py`, `nam_lite.py`, `nam_pack.py`, `sasm.py`, `ssim.py`, `recips_table.json`, `LICENSE`. |

> **Where do the built apps go?**  
> GitHub rejects Git commits containing files larger than 100 MB (and warns above 50 MB). Built installers (`.dmg`, `.exe`) belong in the **Releases** tab of this repository, or can be built locally from [`frontend/`](frontend/README.md) (macOS `.dmg`, Windows NSIS `.exe`).

---

## Feature Showcase

| Workbench Overview | Four Layouts: Workbench |
|---|---|
| ![Workbench Overview](docs/screenshots/workbench-labeled.png) | ![Workbench Layout](docs/screenshots/layout-workbench.png) |

| Classic+ | Rig on Stage |
|---|---|
| ![Classic+](docs/screenshots/layout-classic-plus.png) | ![Rig on Stage](docs/screenshots/layout-stage.jpg) |

| Focus view | NAM Capture Library |
|---|---|
| ![Focus Mode](docs/screenshots/focus-mode.jpg) | ![NAM Library](docs/screenshots/library.png) |

---

## Quick Start

### 1. For live hardware control: install HX Unbound Floor
The offline Workbench, its demo and the test suite need no hardware. To edit a Helix Floor live over USB, start from
HX Unbound Floor firmware built on Line 6's 3.80.0 firmware:
1. Download the official Line 6 stock firmware file **`Helix_Floor_v3.80.0_0x7d01f5efb.hxf`** from Line 6 (`line6.com/software`).
2. Rebuild/patch your own copy of `Helix_Floor_v3.80.0_0x7d01f5efb.hxf` using the [HX Unbound Floor firmware builder](https://suddl3.github.io/hx-unbound-floor/floor-web/) (`https://suddl3.github.io/hx-unbound-floor/floor-web/` in Chrome or Edge on a computer) so **HX Edit Unbound** can run with full hardware support.
3. Rehearse the [recovery procedure](https://github.com/Suddl3/hx-unbound-floor/blob/main/helix-floor/README.md#install-and-recovery), then flash your built `.hxf` onto the Helix Floor with Line 6 Updater.

### 2. macOS (the Electron app)
1. Install official **Line 6 HX Edit 3.82** (`/Applications/Line6/HX Edit.app`).
2. Take the app from **Releases** (`HX-Edit-Unbound-<version>-mac-<arch>.dmg`) and drag it to Applications, or build it from [`frontend/`](frontend/README.md):
   ```bash
   bash frontend/scripts/build-macos.sh
   ```
   The app carries its own Python runtime and the backend, so nothing else has to be installed. The Workbench works on
   Intel and Apple Silicon, and **Workbench &rarr; TONE3000 Publishable Key…** manages the saved key. Close HX Edit
   before using the live Workbench over USB; with no Helix available the app uses its demo preset.
3. See [`docs/README-MACOS.md`](docs/README-MACOS.md) for the current install and feature notes. The older PDF/HTML
   manuals describe the earlier script-based app:
   * English: [`docs/guide/HX-Edit-Unbound-Manual-macOS-EN.pdf`](docs/guide/HX-Edit-Unbound-Manual-macOS-EN.pdf)
   * French (FR): [`docs/guide/HX-Edit-Unbound-Manual-macOS-FR.pdf`](docs/guide/HX-Edit-Unbound-Manual-macOS-FR.pdf)

### 3. Windows (the Electron app)
1. Install official **Line 6 HX Edit 3.82** with its Line 6 USB driver &mdash; the app reads its model catalog.
2. Take the app from **Releases** (`HX-Edit-Unbound-<version>-win-x64.exe`, the NSIS installer) and run it, or build it from [`frontend/`](frontend/README.md):
   ```powershell
   cd frontend
   npm install
   npm run dist:win
   ```
   The installer carries its own Python runtime and the backend, so nothing else has to be installed. The Workbench works on Windows x64, and so does the live Workbench over USB when HX Edit is closed.
3. See [`docs/README-WINDOWS.md`](docs/README-WINDOWS.md) for the current install and feature notes.

---

## Development

The app's source is the Electron frontend in [`frontend/`](frontend/) and the one Python backend in [`backend/`](backend/).
The 9 converter files are in [`backend/lib/`](backend/lib/) and are staged as `lib/` beside `src/` in the packaged app.
The generated backend bundle is written to the ignored `frontend/build/backend/` folder.
For a checkout, install [`backend/requirements-dev.txt`](backend/requirements-dev.txt) into the project `.venv`; it
includes `pyusb` for the live Workbench over USB.

```bash
.venv/bin/python -m pytest -q              # 398 passed, 23 skipped (421 collected) on this Mac
cd frontend && npm test                    # 40 Node tests
bash frontend/scripts/build-macos.sh       # macOS .dmg
python frontend/scripts/build-windows.py   # Windows NSIS .exe, run on Windows
```

The two build workflows in `.github/workflows/` can be run by hand and are reusable. Pushing a `v*` tag runs
`.github/workflows/release.yml`, which builds both and publishes one `.dmg` and one `.exe` on the GitHub Release.
See [`AGENTS.md`](AGENTS.md) for the module layout, the test isolation rules and the guard tests to update with a
change; [`docs/CHANGES.md`](docs/CHANGES.md) records the recent changes.

---

## Credits &amp; Legal Notices

* Built upon [**HX Edit Unbound**](https://github.com/Suddl3/hx-edit-unbound) ([`Suddl3/hx-edit-unbound`](https://github.com/Suddl3/hx-edit-unbound)), [**HX Unbound Floor**](https://github.com/Suddl3/hx-unbound-floor) ([`savedadodo`](https://github.com/savedadodo) / [`Suddl3/hx-unbound-floor`](https://github.com/Suddl3/hx-unbound-floor)), [**`hx-stomp-nam-lite`**](https://github.com/nocaseguy/hx-stomp-nam-lite) ([`nocaseguy`](https://github.com/nocaseguy)), and the converter/port by [**Andrei Eronin**](https://github.com/andreidevs) ([`andreidevs/helix-lt-nam`](https://github.com/andreidevs/helix-lt-nam), [`andreidevs/hx-edit-nam`](https://github.com/andreidevs/hx-edit-nam)).
* Also credits [**Neural Amp Modeler**](https://github.com/sdatkinson/neural-amp-modeler) by Steven Atkinson.
* **Line 6, Helix, and HX Edit** are trademarks of Yamaha Guitar Group. No proprietary Line 6 installers, firmware files, or personal API keys are distributed in this repository.
