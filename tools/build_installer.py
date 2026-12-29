"""Build the transferable, per-user Windows installer from an explicit clean payload."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import pefile

VERSION='1.0.3.3'

ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/'build/installer-payload'
FORBIDDEN={'settings.json','contacts.json','conversation.sqlite3','activity.sqlite3','activity.jsonl','.env'}


def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def safe_file(path):
    if path.is_symlink() or path.is_junction():raise RuntimeError('Links are not packaged: '+path.name)
    if path.name.casefold() in FORBIDDEN or path.suffix.casefold() in ('.dpapi','.db','.sqlite','.sqlite3','.maxvault','.key','.log','.wav'):
        raise RuntimeError('Private or generated file rejected: '+path.name)


def signature(path,publisher):
    script="[Console]::OutputEncoding=[Text.Encoding]::UTF8; $p=[Console]::In.ReadToEnd()|ConvertFrom-Json; $s=Get-AuthenticodeSignature -LiteralPath $p.path; @{valid=($s.Status -eq 'Valid');subject=$s.SignerCertificate.Subject}|ConvertTo-Json -Compress"
    shell=shutil.which('pwsh.exe') or 'powershell.exe'
    result=subprocess.run([shell,'-NoProfile','-NonInteractive','-Command',script],input=json.dumps({'path':str(path)}),capture_output=True,text=True,encoding='utf-8',check=True)
    value=json.loads(result.stdout.strip('\ufeff\r\n '))
    if not value['valid'] or publisher not in value['subject']:raise RuntimeError('Signature verification failed: '+path.name)


def version(path):
    pe=pefile.PE(str(path),fast_load=False)
    try:
        info=pe.VS_FIXEDFILEINFO[0]
        return info.FileVersionMS,info.FileVersionLS
    finally:pe.close()


def prepare(package,runtimes,redist,*,lite=False):
    expected=ROOT/('build/installer-payload-lite' if lite else 'build/installer-payload')
    if STAGE.resolve()!=expected.absolute() or STAGE.is_symlink() or STAGE.is_junction():raise RuntimeError('Invalid staging path')
    marker=STAGE/'.sweety-installer-staging'
    if STAGE.exists():
        if not marker.is_file() or marker.read_text()!='Sweety installer staging':raise RuntimeError('Existing staging directory is not owned by this builder')
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True);marker.write_text('Sweety installer staging')
    files={}
    def copy(source,relative):
        safe_file(source)
        destination=STAGE/relative
        if not destination.resolve().is_relative_to(STAGE.resolve()):raise RuntimeError('Payload path escaped staging')
        destination.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,destination)
        files[relative]={'bytes':destination.stat().st_size,'sha256':digest(destination)}
    exe=package/'Sweety-Assistant.exe'
    if not exe.is_file() or not (package/'_internal/python314.dll').is_file():raise RuntimeError('Fresh Windows package missing')
    copy(exe,'app/Sweety-Assistant.exe')
    for source in sorted((package/'_internal').rglob('*')):
        if source.is_file():copy(source,'app/'+source.relative_to(package).as_posix())
    speech=runtimes/'speech'
    for source in sorted(speech.rglob('*')):
        if not source.is_file():continue
        relative=source.relative_to(speech)
        if source.name=='ggml-base.bin' or source.name=='whisper-cli.exe' or source.suffix.casefold()=='.dll' or source.name.startswith('LICENSE') or source.name=='manifest.json':
            copy(source,'speech/'+relative.as_posix())
    brain=runtimes/'brain'
    for source in ([] if lite else sorted(brain.iterdir())):
        if source.is_file() and (source.name in ('assistant.gguf','llama-server.exe','manifest.json') or source.suffix.casefold()=='.dll' or source.name.startswith('LICENSE')):
            copy(source,'brain/'+source.name)
    for component,model in ([('speech','ggml-base.bin')] if lite else [('speech','ggml-base.bin'),('brain','assistant.gguf')]):
        manifest=json.loads((runtimes/component/'manifest.json').read_text())
        if digest(STAGE/component/model)!=manifest['model_sha256']:raise RuntimeError(component+' model checksum mismatch')
    if not (STAGE/'speech/Release/whisper-cli.exe').is_file() or (not lite and not (STAGE/'brain/llama-server.exe').is_file()):
        raise RuntimeError('Required offline executable absent')
    copy(redist,'redist/VC_redist.x64.exe')
    copy(ROOT/'installer/AFTER-INSTALL.txt','INSTALL-README.txt')
    copy(ROOT/'installer/THIRD-PARTY-NOTICES.txt','THIRD-PARTY-NOTICES.txt')
    python_license=Path(sys.base_prefix)/'LICENSE.txt'
    if python_license.is_file():copy(python_license,'app/PYTHON-LICENSE.txt')
    runtime_version=version(Path(os.environ['SystemRoot'])/'System32/msvcp140.dll')
    if version(redist)<runtime_version:raise RuntimeError('Download the latest Microsoft v14 Redistributable before building this installer.')
    report={'product':'Sweety','version':VERSION,'architecture':'x64','minimum_windows':'10',
            'files':files,'payload_bytes':sum(item['bytes'] for item in files.values()),
            'minimum_msvc_version_ms':runtime_version[0],'minimum_msvc_version_ls':runtime_version[1],
            'microsoft_runtime_url':'https://aka.ms/vc14/vc_redist.x64.exe',
            'personal_profiles_included':False,'offline_speech_included':True,'offline_conversation_included':not lite}
    (STAGE/'PAYLOAD-MANIFEST.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Verified clean payload: '+str(len(files))+' files, '+str(round(report['payload_bytes']/1024**3,2))+' GiB',flush=True)
    return report


def main():
    global STAGE,VERSION
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler',type=Path,default=Path(os.environ.get('LOCALAPPDATA',''))/'Programs/Inno Setup 7/ISCC.exe')
    parser.add_argument('--package',type=Path,default=ROOT/'build/packaged-windows/Sweety-Assistant')
    parser.add_argument('--runtimes',type=Path,default=ROOT/'dist/windows/Sweety-Assistant')
    parser.add_argument('--redist',type=Path,default=ROOT/'.tools/VC_redist.x64.exe')
    parser.add_argument('--reuse-staging',action='store_true')
    parser.add_argument('--stage-only',action='store_true')
    parser.add_argument('--lite',action='store_true',help='Separate smaller installer without the 2.4 GB offline conversation model')
    parser.add_argument('--github-release',action='store_true',help='Build EXE plus data slices for GitHub Releases')
    parser.add_argument('--version',default=VERSION)
    parser.add_argument('--output-dir',type=Path,help='Write a local installer to a separate project output folder')
    args=parser.parse_args()
    if not re.fullmatch(r'\d+\.\d+\.\d+(?:\.\d+)?',args.version):raise ValueError('Invalid installer version')
    VERSION=args.version
    if args.lite:STAGE=ROOT/'build/installer-payload-lite'
    if not args.compiler.is_file():raise RuntimeError('Install official Inno Setup 7 first or pass --compiler')
    signature(args.redist,'Microsoft Corporation')
    if args.reuse_staging:
        report=json.loads((STAGE/'PAYLOAD-MANIFEST.json').read_text())
        if report['offline_conversation_included'] == args.lite:raise RuntimeError('Staging edition differs; rebuild without --reuse-staging')
        for relative,meta in report['files'].items():
            path=STAGE/relative
            if not path.resolve().is_relative_to(STAGE.resolve()) or digest(path)!=meta['sha256']:raise RuntimeError('Reused payload verification failed')
            if relative.startswith('app/') and relative!='app/PYTHON-LICENSE.txt':
                original=args.package/relative[4:]
                if not original.is_file() or digest(original)!=meta['sha256']:raise RuntimeError('App build changed. Re-stage the installer payload.')
    else:report=prepare(args.package,args.runtimes,args.redist,lite=args.lite)
    if args.stage_only:return
    output=args.output_dir.resolve() if args.output_dir else ROOT/'dist/github-release' if args.github_release else ROOT/'dist'
    if not output.resolve().is_relative_to(ROOT.resolve()):raise ValueError('Choose an output folder inside the project')
    output.mkdir(parents=True,exist_ok=True)
    command=[str(args.compiler),'/DPayloadDir='+str(STAGE),'/DOutputDir='+str(output),'/DAppBuildVersion='+VERSION,
             '/DMinRuntimeMS='+str(report['minimum_msvc_version_ms']),'/DMinRuntimeLS='+str(report['minimum_msvc_version_ls']),
             str(ROOT/'installer/Sweety.iss')]
    if args.github_release:command.insert(1,'/DGitHubRelease')
    if args.lite:command.insert(1,'/DLite')
    log=ROOT/'build/installer-compile.log'
    with log.open('w',encoding='utf-8') as stream:
        result=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT)
    if result.returncode:raise RuntimeError('Installer compilation failed. See build/installer-compile.log')
    setup=output/('Sweety-Setup-Lite.exe' if args.lite else 'Sweety-Setup.exe')
    checksum=digest(setup)
    setup.with_suffix('.sha256').write_text(checksum+'  '+setup.name+'\n',encoding='ascii')
    artifact={'file':setup.name,'bytes':setup.stat().st_size,'sha256':checksum,'version':VERSION,
              'windows':'Windows 10/11 x64 (Intel/AMD)','signed':False,'payload_files':len(report['files']),
              'offline_speech':True,'offline_conversation_model':not args.lite,'split_data_files':bool(args.github_release)}
    setup.with_suffix('.json').write_text(json.dumps(artifact,indent=2),encoding='utf-8')
    print(json.dumps(artifact,indent=2),flush=True)


if __name__=='__main__':main()
