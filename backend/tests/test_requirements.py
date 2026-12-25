"""The checkout's requirements carry the same live-USB packages as the bundled runtime."""
from pathlib import Path
import importlib.util


REPO = Path(__file__).resolve().parents[2]
FRONTEND = REPO / 'frontend'


def test_dev_requirements_include_the_live_usb_packages():
    spec = importlib.util.spec_from_file_location('bundle_backend_requirements_test',
                                                  FRONTEND / 'scripts' / 'bundle-backend.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    requirements = [line.partition('#')[0].strip()
                    for line in (REPO / 'backend' / 'requirements-dev.txt').read_text(encoding='utf-8').splitlines()]

    pyusb = next(package for package in module.RUNTIME_PACKAGES if package.lower().startswith('pyusb'))
    libusb = next(package for package in module.WINDOWS_RUNTIME_PACKAGES if package.lower().startswith('libusb-package'))
    assert pyusb in requirements
    assert any(line.startswith(libusb) and 'sys_platform == "win32"' in line for line in requirements)
