"""Package source or current builds, excluding local environments and secrets."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
EXCLUDED = {'.venv', 'venv', '.tools', 'runtime', 'vendor', 'build', 'dist', '__pycache__', '.gradle', '.git', '.idea'}


def github_windows_files():
    root_files = ('.gitignore', '.gitattributes', 'README.md', 'CONTRIBUTING.md', 'setup-windows.ps1', 'build-windows.ps1', 'build-installer.ps1',
                  'Start-Sweety.cmd', 'start-windows.cmd')
    tool_files = ('package_project.py', 'package_windows_setup.py', 'acceptance_windows.py', 'run_unit_checks.py', 'test_package_windows.py', 'test_whatsapp_authorized_windows.py', 'install_update_local.ps1', 'sign_windows.ps1', 'verify_branding.py', 'setup_wake_alarm.ps1', 'sleep_alarm_probe.ps1', 'setup_offline_speech.py', 'setup_conversation.py',
                  'setup_gemini_key.py', 'enable-autostart.ps1', 'smoke_windows.py','test_app_workflow_windows.py','test_app_dialog_workflow_windows.py','build_installer.py','test-installer.ps1','test_music_windows.py','test_stop_native.py','test_reminders_windows.py','test_browser_media_windows.py','test_chrome_tabs_windows.py','test_volume_stability_windows.py','test_speech_gate_windows.py')
    for relative in (*root_files, *(f'tools/{name}' for name in tool_files)):
        path = ROOT / relative
        if not path.is_file() or path.is_symlink():
            raise RuntimeError('Required source file unavailable: ' + relative)
        yield path
    for path in sorted((ROOT/'installer').glob('*')):
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in ('.iss','.txt'):
            yield path
    for base, directories, names in os.walk(ROOT / 'docs', followlinks=False):
        directories[:] = sorted(d for d in directories if not (Path(base)/d).is_symlink() and not (Path(base)/d).is_junction())
        for name in sorted(names):
            path=Path(base)/name
            if path.is_file() and not path.is_symlink() and path.suffix.lower() in ('.md','.svg','.png'):
                yield path
    for base, directories, names in os.walk(ROOT / 'windows', followlinks=False):
        directories[:] = sorted(d for d in directories if d.casefold() not in EXCLUDED
                                and not (Path(base) / d).is_symlink()
                                and not (Path(base) / d).is_junction())
        for name in sorted(names):
            path = Path(base) / name
            if path.is_symlink():
                continue
            if path.suffix.casefold() in ('.py', '.ps1', '.cs', '.txt', '.md'):
                yield path
            elif path.parent == ROOT / 'windows/assets' and path.suffix.casefold() in ('.ico', '.png'):
                yield path


def github_content(path):
    data = path.read_bytes()
    text_file = path.suffix.casefold() in ('.py', '.ps1', '.cs', '.txt', '.md', '.cmd', '.iss') or path.name in ('.gitignore', '.gitattributes')
    if text_file:
        # Match this repository's LF checkout policy and keep source hashes portable.
        data = data.replace(b'\r\n', b'\n')
    if path.suffix.casefold() == '.py':
        # Replace development contact examples consistently in source and tests.
        replacements = {'demo': 'Demo', 'test': 'Test', 'team': 'Team',
                        'sample': 'Sample', 'other': 'Other'}
        def replace_name(match):
            original = match[0]
            replacement = replacements[original.casefold()]
            if original.isupper():
                return replacement.upper()
            return replacement.lower() if original.islower() else replacement
        text = re.sub(r'\b(?:Demo|Test|TEAM|Sample|Other)\b', replace_name,
                      data.decode('utf-8'), flags=re.I)
        data = text.encode('utf-8')
    if text_file:
        patterns = (
            rb'AIza[0-9A-Za-z_-]{30,}', rb'AQ\.[0-9A-Za-z_-]{30,}',
            rb'gh[pousr]_[0-9A-Za-z]{30,}', rb'github_pat_[0-9A-Za-z_]{40,}',
            rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
            rb'C:[\\/]Users[\\/]HP\b',
        )
        if any(re.search(pattern, data, re.I) for pattern in patterns):
            raise RuntimeError('Credential or machine-local data found in ' + path.relative_to(ROOT).as_posix())
    if len(data) > 95 * 1024 * 1024:
        raise RuntimeError('Source file exceeds GitHub package size limit: ' + path.name)
    return data


def make_github_windows_zip():
    DIST.mkdir(exist_ok=True)
    output = DIST / 'Sweety-Windows-GitHub.zip'
    files = {}
    for path in github_windows_files():
        relative = path.relative_to(ROOT).as_posix()
        files[relative] = github_content(path)
    manifest = {name: {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
                for name, data in sorted(files.items())}
    files['SOURCE-MANIFEST.json'] = json.dumps(manifest, indent=2).encode('utf-8')
    temporary = output.with_suffix('.zip.partial')
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name, data in sorted(files.items()):
                archive.writestr('Sweety-Assistant/' + name, data)
        with zipfile.ZipFile(temporary) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError('ZIP verification failed: ' + bad)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({'archive': str(output), 'files': len(files), 'bytes': output.stat().st_size,
                      'sha256': hashlib.sha256(output.read_bytes()).hexdigest()}, indent=2))

def source_files():
    for base, directories, names in os.walk(ROOT,followlinks=False):
        directories[:]=sorted(d for d in directories if d not in EXCLUDED and not (Path(base)/d).is_symlink() and not (Path(base)/d).is_junction())
        for name in sorted(names):
            path=Path(base)/name
            if path.is_symlink():continue
            if name in ('local.properties','.env') or name.startswith('.env.') or path.suffix.lower() in ('.pyc','.keystore','.jks','.log','.zip','.sqlite3','.sqlite','.db','.dpapi','.maxvault','.key'):
                continue
            yield path

def make_zip(path, files):
    print('Writing ' + path.name, flush=True)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for file in files:
            archive.write(file, 'Sweety-Assistant/' + file.relative_to(ROOT).as_posix(),
                          compress_type=zipfile.ZIP_STORED if file.suffix == '.gguf' else zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as archive:
        print('Verifying ' + path.name, flush=True)
        bad = archive.testzip()
        if bad:
            raise RuntimeError('ZIP verification failed: ' + bad)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--github-windows', action='store_true', help='Package clean Windows source without requiring builds')
    args = parser.parse_args()
    if args.github_windows:
        make_github_windows_zip()
        return
    DIST.mkdir(exist_ok=True)
    apk = DIST / 'Sweety-Assistant-debug.apk'
    exe = DIST / 'windows/Sweety-Assistant/Sweety-Assistant.exe'
    if not apk.is_file() or not exe.is_file():
        raise RuntimeError('Build both Android and Windows artifacts first')
    files = list(source_files())
    binaries = sorted(p for p in exe.parent.rglob('*') if p.is_file()) + [apk] + sorted(DIST.glob('sweety-indian-*.wav'))
    source_zip = DIST / 'Sweety-Assistant-source.zip'
    full_zip = DIST / 'Sweety-Assistant-full.zip'
    make_zip(source_zip, files)
    make_zip(full_zip, files + binaries)
    manifest = {}
    for path in (exe, apk, source_zip, full_zip):
        checksum = hashlib.sha256()
        with path.open('rb') as source:
            while block := source.read(4*1024*1024): checksum.update(block)
        manifest[path.relative_to(ROOT).as_posix()] = {'bytes': path.stat().st_size, 'sha256': checksum.hexdigest()}
    (DIST / 'SHA256.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps({name: {'bytes': data['bytes']} for name, data in manifest.items()}, indent=2))

if __name__ == '__main__': main()
