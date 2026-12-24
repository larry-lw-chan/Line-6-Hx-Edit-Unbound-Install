"""Every image embedded in the README or the guides is a real, plain relative path."""
from pathlib import Path
import re
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[2]


def test_document_images_exist_and_have_plain_relative_paths():
    documents = [ROOT / 'README.md', *sorted((ROOT / 'docs').rglob('*.html'))]
    checked = 0

    for document in documents:
        text = document.read_text(encoding='utf-8')
        images = re.findall(r'''<img\b[^>]*\bsrc=["']([^"']+)["']''', text, flags=re.IGNORECASE)
        if document.suffix == '.md':
            images += re.findall(r'!\[[^\]]*\]\(([^)]+)\)', text)

        for image in images:
            if image.startswith(('http://', 'https://', '//')):
                continue
            assert not any(character.isspace() for character in image), image
            relative = unquote(image.split('#', 1)[0].split('?', 1)[0])
            assert not Path(relative).is_absolute(), image
            target = (document.parent / relative).resolve()
            assert target.is_file(), f'{document.relative_to(ROOT)} image does not exist: {image}'
            checked += 1

    assert checked
