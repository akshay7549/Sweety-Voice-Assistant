"""Bundle the standalone Lite installer, guide and checksum into one verified ZIP."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def package(folder):
    folder = Path(folder)
    setup = folder / 'Sweety-Setup-Lite.exe'
    metadata = json.loads(setup.with_suffix('.json').read_text(encoding='utf-8'))
    expected = metadata['sha256']
    if digest(setup) != expected or setup.stat().st_size != metadata['bytes']:
        raise ValueError('Installer differs from build metadata')
    guide = folder / 'INSTALL.txt'
    guide.write_text(
        'Sweety Windows ' + metadata['version'] + '\n\n'
        '1. Right-click Sweety-Windows-Setup.zip and choose Extract All.\n'
        '2. Quit an existing Sweety, then run Sweety-Setup-Lite.exe once.\n'
        '3. Select the permissions you want. Optional access is unchecked on a fresh install.\n'
        '4. For Hey Sweety choose microphone + wake listening; startup is optional.\n'
        '5. Grant Windows microphone/camera privacy access yourself when required.\n'
        '6. Say Hey Sweety, wait for the ready beep, then speak your command.\n\n'
        'Voice feature switches: WhatsApp calling band karo / WhatsApp calling chalu karo.\n'
        'These switch calling on/off; they do not call a contact.\n\n'
        'This ZIP includes Python and offline Hindi/English speech. No BIN files are needed.\n'
        'It excludes the large offline conversation model. Gemini chat needs your own API key,\n'
        'Internet and provider quota. Existing installed models and profiles are preserved.\n'
        'Review/replace in Setup changes the saved permission choices. Keys are not bundled.\n\n'
        'Windows 10/11 Intel/AMD x64 required. Installer is unsigned.\n'
        'Verify in PowerShell: Get-FileHash .\\Sweety-Setup-Lite.exe -Algorithm SHA256\n'
        'Compare with SHA256SUMS.txt before running.\n\n'
        'Hindi: ZIP ko Extract All karein, phir setup EXE ek baar chalayein.\n'
        'Apni permissions select karein. Purane Full BIN files is setup ke saath mix na karein.\n',
        encoding='utf-8')
    checksums = folder / 'SHA256SUMS.txt'
    checksums.write_text(expected + '  ' + setup.name + '\n' + digest(guide) + '  INSTALL.txt\n', encoding='ascii')
    output = folder / 'Sweety-Windows-Setup.zip'
    temporary = output.with_suffix('.zip.partial')
    sources = [setup, guide, checksums]
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sources:
                archive.write(path, path.name)
        with zipfile.ZipFile(temporary) as archive:
            if archive.namelist() != [p.name for p in sources] or archive.testzip():
                raise RuntimeError('Installer ZIP content/CRC verification failed')
            with archive.open(setup.name) as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise RuntimeError('Installer ZIP SHA-256 verification failed')
        if temporary.stat().st_size >= 2 * 1024**3:
            raise ValueError('ZIP exceeds GitHub release asset limit')
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {'file': output.name, 'bytes': output.stat().st_size, 'sha256': digest(output),
            'version': metadata['version'], 'zip_entries': [p.name for p in sources]}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    print(json.dumps(package(parser.parse_args().folder), indent=2))
