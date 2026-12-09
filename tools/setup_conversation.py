"""Install official CPU llama.cpp runtime and Qwen3-4B locally; verify SHA-256."""
import hashlib
import json
from pathlib import Path
import shutil
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'runtime/brain'
CACHE = ROOT / '.tools/brain-downloads'

def fetch(url, headers=None):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'MaxAssistant-Setup', **(headers or {})}), timeout=120)

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while data := f.read(4*1024*1024): h.update(data)
    return h.hexdigest()

def download(url, target, expected):
    if target.exists() and digest(target) == expected: return
    partial = target.with_suffix(target.suffix + '.part')
    offset = partial.stat().st_size if partial.exists() else 0
    with fetch(url, {'Range': f'bytes={offset}-'} if offset else {}) as response:
        if response.status != 206: offset = 0
        with partial.open('ab' if offset else 'wb') as out:
            mark = time.monotonic()
            while data := response.read(1024*1024):
                out.write(data); offset += len(data)
                if time.monotonic() - mark > 15:
                    print(f'{target.name}: {offset//(1024*1024)} MiB downloaded', flush=True); mark = time.monotonic()
    if digest(partial) != expected: raise RuntimeError('Checksum mismatch: ' + target.name)
    partial.replace(target)

def main():
    TARGET.mkdir(parents=True, exist_ok=True); CACHE.mkdir(parents=True, exist_ok=True)
    with fetch('https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5') as r: releases = json.load(r)
    release, asset = next((r, a) for r in releases for a in r['assets'] if a['name'].endswith('-bin-win-cpu-x64.zip'))
    sha = asset['digest'].removeprefix('sha256:')
    archive = CACHE / asset['name']
    print('Official CPU runtime: ' + release['tag_name'], flush=True)
    download(asset['browser_download_url'], archive, sha)
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            if not (TARGET / item.filename).resolve().is_relative_to(TARGET.resolve()): raise RuntimeError('Unsafe ZIP path')
        z.extractall(TARGET)
    with fetch('https://huggingface.co/api/models/Qwen/Qwen3-4B-GGUF') as r: revision = json.load(r)['sha']
    with fetch('https://huggingface.co/api/models/Qwen/Qwen3-4B-GGUF/tree/' + revision) as r: entries = json.load(r)
    model = next(x for x in entries if x['path'].lower().endswith('q4_k_m.gguf'))
    model_url = f'https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/{revision}/' + model['path']
    print('Qwen3-4B multilingual model download (~2.5 GB)', flush=True)
    download(model_url, TARGET / 'assistant.gguf', model['lfs']['oid'])
    for url, name in [(f'https://raw.githubusercontent.com/ggml-org/llama.cpp/{release["tag_name"]}/LICENSE', 'LICENSE-llama.cpp'),
                      ('https://huggingface.co/Qwen/Qwen3-4B/resolve/main/LICENSE', 'LICENSE-model')]:
        with fetch(url) as r: (TARGET/name).write_bytes(r.read())
    (TARGET/'manifest.json').write_text(json.dumps({'runtime_url':asset['browser_download_url'], 'runtime_sha256':sha,
       'model_url':model_url, 'model_sha256':model['lfs']['oid']}, indent=2), encoding='utf-8')
    print('READY: local conversational brain installed in ' + str(TARGET), flush=True)

if __name__ == '__main__': main()
