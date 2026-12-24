#!/usr/bin/env python3
"""Build the Windows desktop app: frontend/vendor/backend (Windows Python runtime + the Workbench backend), then
electron-builder's NSIS installer in frontend/dist. Run on a Windows x64 machine, like build-macos.sh on a Mac.

    python scripts\\build-windows.py
    python scripts\\build-windows.py --skip-live        # extra arguments go to bundle-backend.py

Needs Node.js 22+, npm and uv (it installs the app's own Python runtime). Python 3.10+ runs this script and the
bundler; the packaged app does not need Python: it carries the runtime inside its Resources\\backend.
Everything the Mac build does for macOS — the backend sources, the converter, a runnable Python with the Workbench's
packages — this does for Windows, so Windows runs the same Electron app as macOS (the Workbench and the live Workbench
over USB).
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTEND = HERE.parent


def run(*command, **options):
    print("+ " + " ".join(str(part) for part in command), flush=True)
    return subprocess.run(command, check=True, **options)


def npm_command(*args):
    """npm on Windows is npm.cmd, which Python must hand to the command interpreter."""
    executable = shutil.which("npm") or "npm"
    if sys.platform == "win32" and executable.lower().endswith((".cmd", ".bat")):
        return run(os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", executable, *args, cwd=FRONTEND)
    return run(executable, *args, cwd=FRONTEND)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if sys.platform != "win32":
        print("build-windows.py must run on Windows (the Mac build is build-macos.sh).", file=sys.stderr)
        return 1
    if platform.machine().lower() not in ("amd64", "x86_64"):
        print("The Windows build is x64 only (the Windows app runs on 64-bit Windows).", file=sys.stderr)
        return 1

    # 1. The backend bundle: backend/src, the converter, platform/windows and the app's own Windows Python runtime
    #    (msgpack, Pillow, pyusb and libusb-package for the live Workbench over USB).
    run(sys.executable, str(HERE / "bundle-backend.py"), "--arch", "x64", *args)

    # 2. The app icon (electron-builder reads build/icon.ico; both icons are checked in).
    icon = FRONTEND / "build" / "icon.ico"
    if not icon.is_file():
        print(f"The app icon {icon} is missing; Windows needs build/icon.ico.", file=sys.stderr)
        return 1

    # 3. electron-builder: the NSIS installer in frontend/dist (HX-Edit-Unbound-<version>-win-x64.exe).
    if not (FRONTEND / "node_modules" / "electron-builder").is_dir():
        npm_command("install")
    cli = FRONTEND / "node_modules" / "electron-builder" / "out" / "cli" / "cli.js"
    if not cli.is_file():
        print("electron-builder is not installed: run npm install in frontend first.", file=sys.stderr)
        return 1
    env = dict(os.environ)
    env.setdefault("CSC_IDENTITY_AUTO_DISCOVERY", "false")         # an unsigned test build, as build-macos.sh
    run(shutil.which("node") or "node", str(cli), "--win", "nsis", "--x64", cwd=str(FRONTEND), env=env)
    print("Built frontend/dist/HX-Edit-Unbound-<version>-win-x64.exe")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
