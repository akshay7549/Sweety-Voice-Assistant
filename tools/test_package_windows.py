"""Fresh-profile packaged checks, distinct from a clean-machine installation."""
import argparse,json,os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtimes',type=Path,required=True)
    args=parser.parse_args()
    qa=ROOT/'build/acceptance-frozen-102'
    if qa.exists():raise RuntimeError('Fresh QA directory already exists; choose a new owned QA directory')
    app=qa/'App'
    shutil.copytree(ROOT/'build/packaged-windows/Sweety-Assistant',app,copy_function=os.link)
    shutil.copytree(args.runtimes/'speech',app/'speech',copy_function=os.link)
    exe=app/'Sweety-Assistant.exe';profile=qa/'Profile'
    def run(*arguments):subprocess.run([str(exe),*map(str,arguments)],cwd=app,check=True,timeout=120)
    run('--initialize-profile','--profile-dir',profile)
    run('--self-check','--profile-dir',profile,'--diagnostics-file',qa/'health.json')
    health=json.loads((qa/'health.json').read_text())
    if not (health['ok'] and health['offline_speech_available'] and not health['encrypted_key_loads'] and not health['offline_brain_available']):raise RuntimeError('Lite packaged health failed')
    run('--browser-self-check','--diagnostics-file',qa/'browser.json')
    if not json.loads((qa/'browser.json').read_text())['passed']:raise RuntimeError('Packaged Chrome check failed')
    for name in ('test_app_workflow_windows.py','test_app_dialog_workflow_windows.py'):
        subprocess.run([sys.executable,str(ROOT/'tools'/name),'--worker-exe',str(exe)],cwd=ROOT,check=True,timeout=180)
    report={'frozen_health':True,'fresh_profile':True,'clean_machine_tested':False,'offline_speech':True,
            'offline_brain_intentionally_excluded':True,'chrome_form':True,'native_worker_resume':True,'version':'1.0.2'}
    (qa/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2),flush=True)


if __name__=='__main__':main()
