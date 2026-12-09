"""Editable responsive templates rendered as static HTML."""
from html import escape
import base64
from io import BytesIO
from pathlib import Path
import re
import uuid


THEMES = {
    'Portfolio': ('#192e28', '#e9f0e6', '#acd6b8'),
    'Business': ('#162746', '#f3f6fd', '#c3d5fa'),
    'Event': ('#39203d', '#fff6f0', '#ffceba'),
}


def make_page(template, name, heading, intro, section, details, image=None):
    ink, paper, accent = THEMES[template]
    values = (name, heading, intro, section, details)
    if not name.strip() or not heading.strip() or any(len(text) > 4000 for text in values):
        raise ValueError('Site name and heading required. Use at most 4,000 characters per field.')
    name, heading, intro, section, details = (escape(value.strip()) for value in values)
    photo = ''
    if image is not None:
        from PIL import Image

        if image.stat().st_size > 12_000_000:
            raise ValueError('Choose an image smaller than 12 MB.')
        with Image.open(image) as source, BytesIO() as buffer:
            source.thumbnail((1440, 900))
            source.convert('RGB').save(buffer, 'JPEG', quality=85)
            encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
        photo = f'<img src="data:image/jpeg;base64,{encoded}" alt="">'
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}</title>
<style>
:root {{ color:{ink}; background:{paper}; font-family:"Segoe UI",sans-serif; }}
body {{ margin:0; }}
header, section {{ padding:clamp(1.5rem,5vw,5rem); }}
header {{ background:{ink}; color:white; }}
.hero {{ padding:clamp(2rem,9vw,9rem) clamp(1.5rem,5vw,5rem); background:{accent}; }}
h1 {{ margin:0; max-width:14ch; font-size:clamp(2.6rem,8vw,6rem); line-height:1; letter-spacing:-.045em; }}
h2 {{ font-size:clamp(1.6rem,5vw,3rem); margin:.2em 0; }}
p {{ max-width:64ch; line-height:1.65; white-space:pre-wrap; overflow-wrap:anywhere; }}
img {{ display:block; width:100%; max-width:900px; max-height:420px; object-fit:cover; border-radius:12px; }}
</style></head>
<body><header>{name}</header><main>
<section class="hero"><h1>{heading}</h1><p>{intro}</p>{photo}</section>
<section><h2>{section}</h2><p>{details}</p></section>
</main></body></html>'''


def preview_page(page):
    content = escape(page, quote=True)
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Sweety website preview</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{{background:#111827;color:#fff;font:16px "Segoe UI",sans-serif;padding:20px}}
main{{display:grid;grid-template-columns:minmax(600px,1fr) 390px;gap:20px}}
iframe{{width:100%;height:640px;background:#fff;border:0;border-radius:6px}}
@media(max-width:1050px){{main{{grid-template-columns:minmax(0,1fr)}}}}
</style><main><section><h2>Desktop</h2><iframe title="Desktop" sandbox srcdoc="{content}"></iframe></section>
<section style="max-width:390px"><h2>Mobile</h2><iframe title="Mobile" sandbox srcdoc="{content}"></iframe></section></main></html>'''


def export_page(directory, name, page):
    slug = re.sub(r'[^a-z0-9-]+', '-', name.casefold()).strip('-')[:40] or 'site'
    folder = Path(directory) / (slug + '-' + uuid.uuid4().hex[:8])
    folder.mkdir()
    output = folder / 'index.html'
    output.write_text(page, encoding='utf-8')
    return output
