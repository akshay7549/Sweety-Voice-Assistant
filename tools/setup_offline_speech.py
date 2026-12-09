"""Download verified official Windows whisper.cpp + multilingual base model."""
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'runtime/speech'
CACHE = ROOT / '.tools/speech-downloads'
URL = 'https://github.com/ggml-org/whisper.cpp/releases/download/b5454/whisper-bin-x64.zip'
SHA = '6ba69e3482d7826214f90a6a9c84ca07782aec1e1d0c6a7c30c994fd5d816ccb'

def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'MaxAssistant-Setup'}), timeout=120)

def download(url, target, expected):
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
        return
    partial = target.with_suffix(target.suffix + '.part')
    print('Downloading ' + target.name, flush=True)
    with fetch(url) as response, partial.open('wb') as out:
        shutil.copyfileobj(response, out, length=1024*1024)
    if hashlib.sha256(partial.read_bytes()).hexdigest() != expected:
        raise RuntimeError('Download checksum mismatch: ' + target.name)
    partial.replace(target)

def main():
    TARGET.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / 'whisper-b5454-x64.zip'
    download(URL, archive, SHA)
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            dest = (TARGET / item.filename).resolve()
            if not dest.is_relative_to(TARGET.resolve()):
                raise RuntimeError('Invalid archive path')
        z.extractall(TARGET)
    with fetch('https://huggingface.co/api/models/ggerganov/whisper.cpp') as response:
        revision = json.load(response)['sha']
    with fetch('https://huggingface.co/api/models/ggerganov/whisper.cpp/tree/' + revision) as response:
        entry = next(x for x in json.load(response) if x['path'] == 'ggml-base.bin')
    digest = entry['lfs']['oid']
    model_url = f'https://huggingface.co/ggerganov/whisper.cpp/resolve/{revision}/ggml-base.bin'
    download(model_url, TARGET / 'ggml-base.bin', digest)
    for url, name in [('https://raw.githubusercontent.com/ggml-org/whisper.cpp/b5454/LICENSE', 'LICENSE-whisper.cpp'),
                      ('https://raw.githubusercontent.com/openai/whisper/main/LICENSE', 'LICENSE-model')]:
        with fetch(url) as response:
            (TARGET / name).write_bytes(response.read())
    (TARGET / 'manifest.json').write_text(json.dumps({'binary_url': URL, 'binary_sha256': SHA,
        'model_url': model_url, 'model_sha256': digest}, indent=2), encoding='utf-8')
    print('READY: offline multilingual speech runtime in ' + str(TARGET), flush=True)

if __name__ == '__main__': main()
