<p align="center">
  <img src="frontend/images/hx-edit-unbound-icon.png" alt="HX Edit Unbound" width="96">
</p>

<h1 align="center">Line 6 HX Edit Unbound 1.1 &mdash; Windows &amp; macOS Installers</h1>

<p align="center">
  Installers, scripts, full source code, companion tools, and bilingual documentation (EN / FR) for <b>Windows</b> and <b>macOS</b> in two separate folders.
</p>

<p align="center">
  Custom firmware for the Line 6 Helix Floor (3.80.0), built by patching your own copy of Line 6's stock firmware file on your own computer. Part of the <a href="https://github.com/Suddl3/hx-unbound">HX Unbound</a> community.<br>
  <a href="https://suddl3.github.io/hx-unbound-floor/floor-web/">Open the firmware builder</a> (Chrome or Edge, on a computer).
</p>

> **Warning:** Unofficial and experimental. Not affiliated with, endorsed by or supported by Line 6 or Yamaha Guitar Group. Installing modified firmware is at your own risk and may void your warranty. No firmware is distributed here, and a built file must never be shared. Rehearse the [recovery](https://github.com/Suddl3/hx-unbound-floor/blob/main/helix-floor/README.md#install-and-recovery) before you install anything.

> **New in this release — Functional Built-in Tuner:** This version adds a working **Tuner** directly in the top bar of HX Edit Unbound (listening over your Helix Floor USB audio input on Windows, or Web Audio input in the offline Workbench browser mode), alongside Workbench, Focus Mode, NAM Library, TONE3000, Art Packs, and Level Presets.

<p align="center">
  <img src="frontend/images/picker-showcase.png" alt="HX Edit Unbound Workbench with Built-in Tuner" width="900">
</p>

<p align="center">
  <em>Built-in functional Tuner in the top bar (listening on Line 6 Helix USB audio input)</em>
  <img src="frontend/images/tuner-preview.png" alt="Built-in Functional Tuner" width="376"><br>
</p>

<p align="center">
  <em>Added the API public key function for Tone3000 to the main menu</em>
  <img src="frontend/images/tone 3000 menu Key.jpg" alt="Menu Functional Tone3000 Api Key" width="900"><br>
  <img src="frontend/images/tone 3000 Key.jpg" alt="Check API Key" width="900"><br>
</p>
  
---

## Repository Structure

| Folder | What it is | Main Contents |
|---|---|---|
| [`frontend/`](frontend/) | **The Electron app** (macOS today, Windows on the way) | `src/` (main process, preload, the page's host, menus, library, live session, TONE3000 key window), its node tests, `scripts/bundle-backend.py` and the packager. |
| [`frontend/images/`](frontend/images/) | **Gallery / Assets** | All application screenshots and icon assets used in documentation and this page (`36` screenshots + app icon). |
| [`backend/`](backend/) | **The Python backend** (one copy, both systems) | `src/` (the Python modules, `workbench.html`, `focus_view.html` with their JS and pictures), `platform/windows/` (the C# helpers, `NamLibrary.exe`, `prepare-hx-edit.ps1`), `platform/macos/` (the ObjC sources, the Frida scripts injected into HX Edit), `tests/`, `requirements-dev.txt`, `requirements-train.txt`. |
| [`packaging/windows/`](packaging/windows/) | **Windows launchers** (the script-based app) | `setup.ps1`, `start.ps1`, `demo-workbench.ps1`, `install-nam-training.ps1`: they set up and launch the Windows live app (HX Edit's own pane + the C# helpers) until the Electron app takes Windows over. |
| [`docs/`](docs/) | **Documentation** | The EN &amp; FR manuals (`guide/`, PDF + HTML), `CHANGES.md`, the design notes (`FLOOR-SETUP.md`, `FLOOR-WORKFLOW.md`, `PRODUCT-VISION.md`, `OPTIMIZE-AB.md`), the platform guides (`README-WINDOWS.md`, `README-MACOS.md`) and the screenshots. |
| `lib/` | **Companion tools (dependencies)** | `helix-lt-nam/` (the NAM converter) and `hx-unbound-floor/` (the Floor tools), shared by both systems. |

> **Where do the built apps go?**  
> GitHub rejects Git commits containing files larger than 100 MB (and warns above 50 MB). Built installers (`.dmg`, `.zip`, `.exe`) belong in the **Releases** tab of this repository, or can be built locally from [`frontend/`](frontend/README.md) (macOS `.dmg`/`.zip`) and `backend/src/build-windows.py` (the Windows portable ZIP).

---

## Feature Showcase

| Workbench Overview | Four Layouts: Workbench |
|---|---|
| ![Workbench Overview](frontend/images/workbench-labeled.png) | ![Workbench Layout](frontend/images/layout-workbench.png) |

| Classic+ | Rig on Stage |
|---|---|
| ![Classic+](frontend/images/layout-classic-plus.png) | ![Rig on Stage](frontend/images/layout-stage.jpg) |

| Focus Mode | NAM Capture Library |
|---|---|
| ![Focus Mode](frontend/images/focus-mode.jpg) | ![NAM Library](frontend/images/library.png) |

| Built-in TONE3000 Browser | Level Presets &amp; Art Packs |
|---|---|
| ![TONE3000](frontend/images/tone3000.png) | ![Level Presets](frontend/images/levels.png) |

---

## Quick Start

### 1. Required First Step: Build &amp; Flash the Custom Helix Floor Firmware (3.80.0)
Before using the full editor features (NAM blocks, NAM Library, TONE3000, Focus View, and Floor Art Packs):
1. Download the official Line 6 stock firmware file **`Helix_Floor_v3.80.0_0x7d01f5efb.hxf`** from Line 6 (`line6.com/software`).
2. Rebuild/patch your own copy of `Helix_Floor_v3.80.0_0x7d01f5efb.hxf` using the [HX Unbound Floor firmware builder](https://suddl3.github.io/hx-unbound-floor/floor-web/) (`https://suddl3.github.io/hx-unbound-floor/floor-web/` in Chrome or Edge on a computer) so **HX Edit Unbound** can run with full hardware support.
3. Rehearse the [recovery procedure](https://github.com/Suddl3/hx-unbound-floor/blob/main/helix-floor/README.md#install-and-recovery), then flash your built `.hxf` onto the Helix Floor with Line 6 Updater (keep the generated `.live.json` file if you plan to send Art Packs / Focus View artwork to your Floor).
4. Once installed, this release also gives you the newly added **functional Tuner** inside HX Edit Unbound.

### 2. macOS (the Electron app)
1. Install official **Line 6 HX Edit 3.82** (`/Applications/Line6/HX Edit.app`).
2. Take the app from **Releases** (`HX-Edit-Unbound-<version>-mac-<arch>.dmg` or `.zip`) and drag it to Applications, or build it from [`frontend/`](frontend/README.md):
   ```bash
   bash frontend/scripts/build-macos.sh
   ```
   The app carries its own Python runtime and the backend, so nothing else has to be installed. The Workbench (the editor) works on Intel and Apple Silicon; **File &rarr; Live HX Edit NAM…** (Apple Silicon) launches HX Edit with NAM and TONE3000, and **Workbench &rarr; TONE3000 Publishable Key…** manages the saved key.
3. See [`docs/README-MACOS.md`](docs/README-MACOS.md) and the macOS manuals before installing:
   * English: [`docs/guide/HX-Edit-Unbound-Manual-macOS-EN.pdf`](docs/guide/HX-Edit-Unbound-Manual-macOS-EN.pdf)
   * French (FR): [`docs/guide/HX-Edit-Unbound-Manual-macOS-FR.pdf`](docs/guide/HX-Edit-Unbound-Manual-macOS-FR.pdf)

### 3. Windows (`packaging/windows/`) &mdash; the script-based app
1. Install official **Line 6 HX Edit 3.82** (with Line 6 USB driver) and **Python 3.10+ 64-bit**.
2. Set up and start it from PowerShell:
   ```powershell
   cd packaging\windows
   .\setup.ps1
   .\start.ps1
   ```
   *(Run `.\start.ps1 -ToneKey` anytime to manage your saved TONE3000 Publishable Key, `-Demo` for the offline Workbench, `-Safe` for the conservative profile.)*
3. Manuals:
  * English: [`docs/guide/HX-Edit-Unbound-Manual-EN.pdf`](docs/guide/HX-Edit-Unbound-Manual-EN.pdf)
  * French (FR): [`docs/guide/HX-Edit-Unbound-Manual-FR.pdf`](docs/guide/HX-Edit-Unbound-Manual-FR.pdf)

---

## Credits &amp; Legal Notices

* Built upon [**HX Edit Unbound**](https://github.com/Suddl3/hx-edit-unbound) ([`Suddl3/hx-edit-unbound`](https://github.com/Suddl3/hx-edit-unbound)), [**HX Unbound Floor**](https://github.com/Suddl3/hx-unbound-floor) ([`savedadodo`](https://github.com/savedadodo) / [`Suddl3/hx-unbound-floor`](https://github.com/Suddl3/hx-unbound-floor)), [**`hx-stomp-nam-lite`**](https://github.com/nocaseguy/hx-stomp-nam-lite) ([`nocaseguy`](https://github.com/nocaseguy)), and the converter/port by [**Andrei Eronin**](https://github.com/andreidevs) ([`andreidevs/helix-lt-nam`](https://github.com/andreidevs/helix-lt-nam), [`andreidevs/hx-edit-nam`](https://github.com/andreidevs/hx-edit-nam)).
* Also credits [**Neural Amp Modeler**](https://github.com/sdatkinson/neural-amp-modeler) by Steven Atkinson.
* **Line 6, Helix, and HX Edit** are trademarks of Yamaha Guitar Group. No proprietary Line 6 installers, firmware files, or personal API keys are distributed in this repository.
