"""Prepare bounded read-only previews without running the selected file."""
from .file_workflow import fingerprint


def prepare(path, expected):
    if fingerprint(path) != expected: raise ValueError('File preview se pehle badal gayi.')
    extension = path.suffix.casefold()
    payload = {'path': path, 'sha256': expected}
    if extension in ('.png', '.jpg', '.jpeg', '.bmp', '.gif', '.webp'):
        from PIL import Image
        with Image.open(path) as image:
            if image.width * image.height > 40000000: raise ValueError('Image preview bahut badi hai.')
            image.thumbnail((900, 600)); payload['image'] = image.convert('RGB').copy()
    elif extension in ('.txt', '.md', '.csv', '.log', '.json', '.pdf', '.docx'):
        from .file_tools import document_text
        text = document_text(path)[:50000]
        if extension in ('.pdf','.docx') and not text.strip():
            raise ValueError('Is document mein extractable text nahi mila; local text preview verify nahi kar sakti.')
        payload['text'] = text
    else:
        raise ValueError('Preview: text, PDF, DOCX aur images supported hain. Executable files nahi chalaye jayenge.')
    if fingerprint(path) != expected: raise ValueError('Read ke dauran file badal gayi.')
    return payload
