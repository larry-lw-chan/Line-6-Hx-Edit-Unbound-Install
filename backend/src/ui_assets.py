"""Where the GUI's files are: its HTML pages, their JavaScript, the pictures they show and the display-name table.

They live in `frontend/ui/` with the Electron app. In a checkout that is two levels above this module; the packaged
Electron backend carries the same folder as `ui/` beside `src/` (bundle-backend.py copies it), where
`ROOT.parent / 'ui'` finds it.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
UI = HERE.parent / 'ui'
if not UI.is_dir():                               # a checkout
    UI = HERE.parent.parent / 'frontend' / 'ui'
