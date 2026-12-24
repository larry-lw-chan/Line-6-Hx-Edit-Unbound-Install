"""Where the GUI's files are: its HTML pages, their JavaScript, the pictures they show and the display-name table.

They live in `frontend/ui/` with the Electron app; the native GUI helpers (C#/ObjC/Frida) are in `frontend/platform/`.
In a checkout those are two levels above this module; the packaged Electron backend carries the same folders as
`ui/` and `platform/` beside `src/` (bundle-backend.py copies them), where `ROOT.parent / 'ui'` finds them.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
if (HERE.parent / 'ui').is_dir():                 # the packaged backend (vendor/backend or Contents/Resources/backend)
    UI = HERE.parent / 'ui'
    PLATFORM = HERE.parent / 'platform'
else:                                             # a checkout: frontend/ui and frontend/platform
    UI = HERE.parent.parent / 'frontend' / 'ui'
    PLATFORM = HERE.parent.parent / 'frontend' / 'platform'
