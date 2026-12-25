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


def test_lib_holds_only_the_nine_flat_converter_files():
    converter = {'LICENSE', 'hx_ctl.py', 'hx_dfu_reboot.py', 'nam2ir.py', 'nam_lite.py', 'nam_pack.py',
                 'recips_table.json', 'sasm.py', 'ssim.py'}
    lib = REPO / 'backend' / 'lib'
    assert {path.name for path in lib.iterdir() if path.is_file()} == converter
    assert not (REPO / 'lib').exists()
    assert not (lib / 'helix-lt-nam').exists() and not (lib / 'hx-unbound-floor').exists()


def test_the_bundler_stages_the_converter_flat_in_lib(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location('bundle_backend_flat_lib_test',
                                                  REPO / 'frontend' / 'scripts' / 'bundle-backend.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    copied = module.copy_converter(tmp_path)
    assert set(copied) == {'LICENSE', 'hx_ctl.py', 'hx_dfu_reboot.py', 'nam2ir.py', 'nam_lite.py', 'nam_pack.py',
                           'recips_table.json', 'sasm.py', 'ssim.py'}
    assert {path.name for path in (tmp_path / 'lib').iterdir()} == set(copied)
    assert not (tmp_path / 'lib' / 'helix-lt-nam').exists()


def test_the_build_bundle_lives_under_frontend_build():
    import importlib.util
    import json

    frontend = REPO / 'frontend'
    spec = importlib.util.spec_from_file_location('bundle_backend_output_test',
                                                  frontend / 'scripts' / 'bundle-backend.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.BUNDLE_OUTPUT == frontend / 'build' / 'backend'
    assert not (frontend / 'vendor').exists()
    package = json.loads((frontend / 'package.json').read_text(encoding='utf-8'))
    assert {'from': 'build/backend', 'to': 'backend'} in package['build']['extraResources']
    assert '/frontend/build/backend/' in (REPO / '.gitignore').read_text(encoding='utf-8')
