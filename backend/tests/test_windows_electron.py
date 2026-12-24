"""The Windows desktop build is the Electron app: bundle-backend.py stages a Windows Python runtime (python.exe,
msgpack, Pillow, pyusb, libusb-package), build-windows.py makes the NSIS installer, and the CI workflow runs them.
The old script-based Windows launchers (packaging/windows) are gone."""
import importlib.util
import json
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
FRONTEND = REPO / 'frontend'


def bundler():
    spec = importlib.util.spec_from_file_location('bundle_backend_windows_test', FRONTEND / 'scripts' / 'bundle-backend.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_npm_dist_win_builds_the_runtime_then_the_electron_installer():
    package = json.loads((FRONTEND / 'package.json').read_text(encoding='utf-8'))
    assert package['scripts']['dist:win'] == 'python scripts/build-windows.py'
    script = (FRONTEND / 'scripts' / 'build-windows.py').read_text(encoding='utf-8')
    assert 'bundle-backend.py' in script and '"--arch", "x64"' in script
    assert '"--win", "nsis", "--x64"' in script
    workflow = (REPO / '.github' / 'workflows' / 'build-windows.yml').read_text(encoding='utf-8')
    assert 'runs-on: windows-latest' in workflow
    assert 'python scripts/build-windows.py' in workflow and 'npm test' in workflow
    assert 'frontend/dist/HX-Edit-Unbound-*.exe' in workflow


def test_the_final_word_is_not_the_old_script_installer_any_more():
    assert not (REPO / 'packaging' / 'windows').exists()
    assert not (BACKEND / 'src' / 'build-windows.py').exists()


def test_the_windows_bundler_copies_the_windows_platform(monkeypatch, tmp_path):
    module = bundler()
    monkeypatch.setattr(module.sys, 'platform', 'win32')
    target = module.copy_platform(tmp_path)
    assert target == tmp_path / 'platform' / 'windows'
    assert (target / 'focus_view.cs').is_file() and (target / 'NamLibrary.cs').is_file()
    assert (target / 'NamLibrary.exe').is_file()          # the platform copy keeps its committed binary


def test_the_windows_runtime_is_uvs_windows_python_with_the_usb_packages(monkeypatch, tmp_path):
    module = bundler()
    cache = tmp_path / 'python'
    source = cache / 'cpython-3.13.7-windows-x86_64-none'
    (source / 'Lib').mkdir(parents=True)
    (source / 'python.exe').write_bytes(b'exe')
    (source / 'python313.dll').write_bytes(b'dll')
    (source / 'Lib' / 'os.py').write_text('', encoding='utf-8')
    output = tmp_path / 'out'
    output.mkdir()
    calls = []
    monkeypatch.setattr(module, 'run', lambda *command, **options: calls.append(command))
    python = module._install_windows_runtime(output, cache)
    assert python == output / 'runtime' / 'python.exe'
    assert (output / 'runtime' / 'python.exe').is_file()
    assert (output / 'runtime' / 'python313.dll').is_file()
    installed = [call[-1] for call in calls if '-m' in call]
    assert 'libusb-package==1.0.30.1' in installed and 'pyusb==1.3.1' in installed
    assert not any('frida' in str(part) for call in calls for part in call)
    assert calls[-1][-1] == 'import msgpack, PIL, usb, libusb_package'
