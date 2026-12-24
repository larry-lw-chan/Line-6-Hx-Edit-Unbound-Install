"""Every image the README embeds is a real, plain relative path in the repository."""
from pathlib import Path
import re
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[2]


def test_readme_images_exist_and_have_plain_relative_paths():
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    markdown = re.findall(r'!\[[^\]]*\]\(([^)]+)\)', text)
    html = re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', text, flags=re.IGNORECASE)
    images = markdown + html

    assert images
    for image in images:
        assert not any(character.isspace() for character in image), image
        assert not image.startswith(('http://', 'https://', '//')), image
        relative = unquote(image.split('#', 1)[0].split('?', 1)[0])
        assert (ROOT / relative).is_file(), f'README image does not exist: {image}'
