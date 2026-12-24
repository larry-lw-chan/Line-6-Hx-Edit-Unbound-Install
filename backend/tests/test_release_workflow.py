"""A tag release builds the macOS and Windows Electron apps and publishes the installers on the GitHub Release."""
from pathlib import Path
import re

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / '.github' / 'workflows'


def test_a_new_tag_builds_both_apps_and_publishes_their_installers():
    text = (WORKFLOWS / 'release.yml').read_text(encoding='utf-8')
    assert re.search(r'^on:\n  push:\n    tags:\n      - "v\*"', text, re.M)
    assert 'uses: ./.github/workflows/build-macos.yml' in text
    assert 'uses: ./.github/workflows/build-windows.yml' in text
    assert 'needs: [build-macos, build-windows]' in text
    assert 'actions/download-artifact@v4' in text
    assert 'pattern: hx-edit-unbound-desktop-*' in text and 'merge-multiple: true' in text
    assert 'softprops/action-gh-release@v2' in text and 'generate_release_notes: true' in text
    assert 'permissions:\n      contents: write' in text
    assert 'release/*.dmg' in text and 'release/*.exe' in text
    assert '.zip' not in text and '.blockmap' not in text


def test_the_platform_builds_are_reusable_and_do_not_duplicate_tag_releases():
    for name in ('build-macos.yml', 'build-windows.yml'):
        text = (WORKFLOWS / name).read_text(encoding='utf-8')
        assert 'workflow_call:' in text and 'workflow_dispatch:' in text
        assert not re.search(r'^  push:\n', text, re.M), name
        assert 'upload-artifact@v4' in text
