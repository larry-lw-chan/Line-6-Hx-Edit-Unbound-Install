"""The architecture rule: GUI files live in frontend/ui; backend/src is Python only."""
from pathlib import Path

import ui_assets

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / 'backend' / 'src'
UI = REPO / 'frontend' / 'ui'


def test_gui_pages_scripts_and_pictures_live_in_frontend_ui():
    assert ui_assets.UI == UI
    for name in ('workbench.html', 'focus_view.html', 'library_card.html', 'tone_card.html', 'tone_side.html',
                 'workbench_layout.js', 'focus_view.js', 'tone_view.js', 'nam_view.js', 'floor_packs.js',
                 'real_names.csv'):
        assert (UI / name).is_file(), name
    for folder in ('helix_model_icons', 'focus_backgrounds', 'nam_capture_icons', 'nam_category_icons', 'nav_images'):
        assert (UI / folder).is_dir(), folder


def test_backend_src_is_python_only():
    files = [path for path in SRC.iterdir() if path.is_file() and not path.name.startswith('.')]
    assert files
    assert {path.suffix for path in files} <= {'.py', '.pyw'}


def test_there_is_no_native_platform_layer():
    assert not hasattr(ui_assets, 'PLATFORM')
    assert not (REPO / 'frontend' / 'platform').exists()
    assert not (REPO / 'backend' / 'platform').exists()
    # the legacy HX Edit launchers and native pane drivers are gone
    for name in ('start-hx-edit-nam.pyw', 'start-hx-edit-nam-macos.py', 'tone_browser.py', 'tone_preview.py'):
        assert not (REPO / 'backend' / 'src' / name).exists(), name
