"""Read official release metadata and download checksum-verified installers.

This never starts an installer, replaces a running app, or changes user settings.
"""
import hashlib
import json
import os
import time
from pathlib import Path
import re
import urllib.parse
import urllib.request

REPOSITORY = 'akshay7549/Sweety-Voice-Assistant'
API = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'


def version_tuple(value):
    if not isinstance(value, str) or not re.fullmatch(r'v?\d+\.\d+\.\d+', value):
        raise ValueError('Unsupported release version')
    return tuple(int(part) for part in value.removeprefix('v').split('.'))


def release_offer(release, current):
    newer = version_tuple(release['tag_name']) > version_tuple(current)
    if release.get('draft') or release.get('prerelease'):
        raise ValueError('Only published stable releases are supported')
    selected = None
    # A standalone Lite setup is suitable for a direct download. Full installers
    # with .bin slices must be downloaded together via the official release page.
    for asset in release.get('assets', []):
        if asset.get('name') == 'Sweety-Setup-Lite.exe':
            selected = asset
            break
    result = {'update_available': newer, 'version': release['tag_name'],
              'release_page': f'https://github.com/{REPOSITORY}/releases/tag/{release["tag_name"]}',
              'installer': None, 'automatic_install': False}
    if selected:
        url = selected['browser_download_url']
        parsed = urllib.parse.urlsplit(url)
        expected = f'/{REPOSITORY}/releases/download/{release["tag_name"]}/Sweety-Setup-Lite.exe'
        checksum = selected.get('digest', '')
        if (parsed.scheme != 'https' or parsed.netloc != 'github.com' or parsed.path != expected
                or parsed.query or parsed.fragment or not re.fullmatch(r'sha256:[a-f0-9]{64}', checksum)
                or type(selected.get('size')) is not int or not 0 < selected['size'] < 2_000_000_000):
            raise ValueError('Release installer metadata verification failed')
        result['installer'] = {'url': url, 'bytes': selected['size'], 'sha256': checksum[7:],
                               'name': selected['name']}
    return result


def check(current):
    request = urllib.request.Request(API, headers={'Accept': 'application/vnd.github+json',
                                                 'User-Agent': 'Sweety-Update-Check'})
    with urllib.request.urlopen(request, timeout=20) as response:
        body = response.read(1_000_001)
    if len(body) > 1_000_000:
        raise ValueError('Release metadata too large')
    return release_offer(json.loads(body), current)


def check_cached(current, directory):
    """At most one automatic check per day; never hold up mic/startup."""
    path=Path(directory)/'update-check.json'
    if path.is_file() and path.stat().st_size < 1_000_000:
        try:
            previous=json.loads(path.read_text(encoding='utf-8'))
            age=time.time()-previous['checked_at']
            if previous.get('current_version')==current and 0 <= age < 86400:
                return previous['offer']
        except (ValueError,KeyError,TypeError):pass
    offer=check(current)
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps({'checked_at':time.time(),'current_version':current,'offer':offer}),encoding='utf-8')
    os.replace(temporary,path)
    return offer


def download(offer, directory, *, cancelled=lambda: False, progress=lambda _: None):
    installer = offer.get('installer')
    if not offer.get('update_available') or not installer:
        raise ValueError('No verified standalone update available; use the release page')
    # Revalidate metadata even when called with a previously displayed offer.
    validated = release_offer({'tag_name': offer['version'], 'assets': [{
        'name': installer['name'], 'size': installer['bytes'],
        'digest': 'sha256:' + installer['sha256'], 'browser_download_url': installer['url']}]}, '0.0.0')['installer']
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / validated['name']
    partial = directory / (validated['name'] + '.partial')
    if destination.exists() or partial.exists():
        raise ValueError('Download file already exists; choose a different folder')
    digest = hashlib.sha256()
    size = 0
    created = False
    try:
        request = urllib.request.Request(validated['url'], headers={'User-Agent': 'Sweety-Update-Download'})
        with urllib.request.urlopen(request, timeout=30) as response, partial.open('xb') as stream:
            created = True
            if urllib.parse.urlsplit(response.url).scheme != 'https':
                raise ValueError('Update download requires HTTPS')
            while chunk := response.read(1024 * 1024):
                if cancelled():
                    raise RuntimeError('Update download stopped')
                size += len(chunk)
                if size > validated['bytes']:
                    raise ValueError('Update size mismatch')
                stream.write(chunk)
                digest.update(chunk)
                progress(f'Update download: {size * 100 // validated["bytes"]}%')
        if size != validated['bytes'] or digest.hexdigest() != validated['sha256']:
            raise ValueError('Update checksum mismatch; installer discarded')
        os.rename(partial, destination)
        return {'file': str(destination), 'sha256_verified': True, 'started': False}
    finally:
        if created:partial.unlink(missing_ok=True)
