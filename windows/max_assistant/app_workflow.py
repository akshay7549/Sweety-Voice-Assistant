"""Run a bounded sequence of observed controls in one Windows app."""
import hashlib
import json
import subprocess
from dataclasses import dataclass,asdict
from pathlib import Path

from .core import Action


@dataclass
class WorkflowCheckpoint:
    completed: int = 0
    last_controls: list | None = None
    input_uncertain: bool = False
    expected_after_input: str = ''
    plan_digest: str = ''
    before_value_digest: str = ''
    last_set_label: str = ''
    last_set_digest: str = ''


def text_digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


class WorkflowJournal:
    """Authenticated current-user checkpoint, never automatically executed."""
    def __init__(self,directory):self.path=Path(directory)/'app-workflow.dpapi'
    def save(self,action,target,checkpoint):
        from .credentials import _crypt
        import os,uuid
        data=json.dumps({'version':1,'action':{'kind':action.kind,'args':action.args},'target':target,'checkpoint':asdict(checkpoint)},ensure_ascii=False).encode('utf-8')
        if len(data)>100000:raise ValueError('Workflow checkpoint too large')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary=self.path.with_name(self.path.name+'.'+uuid.uuid4().hex+'.tmp')
        try:temporary.write_bytes(_crypt(data,True));os.replace(temporary,self.path)
        finally:temporary.unlink(missing_ok=True)
    def load(self):
        from .credentials import _crypt
        if not self.path.exists():return None
        if self.path.stat().st_size>200000:raise ValueError('Invalid workflow checkpoint')
        data=json.loads(_crypt(self.path.read_bytes(),False).decode('utf-8'))
        if data.get('version')!=1 or data['action']['kind']!='app_workflow':raise ValueError('Invalid workflow checkpoint')
        action=Action(**data['action']);checkpoint=WorkflowCheckpoint(**data['checkpoint'])
        return action,data['target'],checkpoint
    def clear(self):self.path.unlink(missing_ok=True)


def run_workflow(action, observe_or_act, stopped, wait, checkpoint=None, *, on_change=lambda _:None, progress=lambda _:None, recoveries=2):
    app = action.args['app'].strip()
    steps = json.loads(action.args['steps_json'])
    if not app or not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ValueError('Choose one app and one to twelve steps.')
    for step in steps:
        if (not isinstance(step, dict) or set(step) != {'label', 'operation', 'value'}
                or any(not isinstance(value, str) or len(value) > 1000 for value in step.values())
                or not step['label'].strip() or step['operation'] not in ('activate', 'set')):
            raise ValueError('Each step needs an exact label, activate or set, and a value.')
    if steps[-1]['operation'] == 'activate' and not steps[-1]['value'].strip():
        raise ValueError('The last activation needs an exact expected result label.')

    def inspect():
        return json.loads(observe_or_act(Action('app_controls', {'app': app})))['controls']

    def ensure_running():
        if stopped():
            raise RuntimeError('App workflow stopped.')

    if checkpoint is None:
        checkpoint = WorkflowCheckpoint()
    signature=text_digest(json.dumps({'app':app.casefold(),'steps':steps},sort_keys=True,ensure_ascii=False))
    if checkpoint.plan_digest and checkpoint.plan_digest!=signature:raise ValueError('Workflow plan badal gaya; purana checkpoint use nahi hoga.')
    if not 0<=checkpoint.completed<=len(steps):raise ValueError('Invalid workflow checkpoint position')
    checkpoint.plan_digest=signature
    resuming=bool(checkpoint.completed or checkpoint.input_uncertain)
    on_change(checkpoint)
    completed = checkpoint.completed
    for number, step in enumerate(steps[completed:], completed + 1):
        setting = step['operation'] == 'set'
        label = step['label'].strip().casefold()
        try:
            progress(f'{app}: {number}/{len(steps)} — screen dekh rahi hoon')
            for attempt in range(6):
                ensure_running()
                try:
                    controls = inspect()
                except PermissionError:
                    raise
                except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                    if attempt == 5:
                        raise
                else:
                    if resuming and checkpoint.input_uncertain:
                        editable=[c for c in controls if c['name'].strip().casefold()==label and c.get('edit')]
                        applied=(setting and len(editable)==1 and editable[0].get('value_digest')==text_digest(step['value']))
                        if not setting:applied=bool(checkpoint.expected_after_input) and any(c['name'].strip().casefold()==checkpoint.expected_after_input for c in controls)
                        if applied:
                            completed+=1;checkpoint.completed=completed;checkpoint.last_controls=controls
                            checkpoint.input_uncertain=False;resuming=False
                            if setting:checkpoint.last_set_label=label;checkpoint.last_set_digest=text_digest(step['value'])
                            on_change(checkpoint);break
                        unchanged=setting and len(editable)==1 and bool(checkpoint.before_value_digest) and editable[0].get('value_digest')==checkpoint.before_value_digest
                        if not unchanged:
                            raise RuntimeError('Pichhle input ka result abhi unclear hai; input dobara nahi bheja. App ki state check karein.')
                        checkpoint.input_uncertain=False;on_change(checkpoint)
                    if resuming and checkpoint.last_set_label:
                        previous=[c for c in controls if c['name'].strip().casefold()==checkpoint.last_set_label and c.get('edit')]
                        if len(previous)!=1 or previous[0].get('value_digest')!=checkpoint.last_set_digest:
                            raise RuntimeError('Pichhle completed text mein change hua; use overwrite ya repeat nahi kiya.')
                    matches = [control for control in controls if control['name'].strip().casefold() == label
                               and control['edit' if setting else 'activate']]
                    if len(matches) > 1:
                        raise ValueError('More than one matching control is visible.')
                    if matches:
                        break
                wait(min(.2*(attempt+1),.6))
            else:
                raise ValueError('Requested control is unavailable.')

            if completed == number:
                continue
            resuming = False
            field = 'text' if setting else 'expected_text'
            operation = 'set_app_field' if setting else 'activate_app_control'
            ensure_running()
            expected = '' if setting else step['value'].strip().casefold()
            before = {control['name'].strip().casefold() for control in controls}
            checkpoint.expected_after_input = expected if expected not in before else ''
            checkpoint.before_value_digest=matches[0].get('value_digest','') if setting else ''
            checkpoint.input_uncertain = True
            on_change(checkpoint)
            try:
                result = json.loads(observe_or_act(Action(operation, {
                    'app': app, 'id': matches[0]['id'], field: step['value'],
                })))
            except Exception as error:
                if getattr(error,'attempted',True) is False:
                    checkpoint.input_uncertain=False;on_change(checkpoint)
                raise
            if not result.get('input_sent'):
                raise RuntimeError('Input was not dispatched.')
            if not result.get('verified') and not setting and step['value'].strip():
                if expected not in before or app.casefold() == 'calculator':
                    for _ in range(3):
                        wait(.3)
                        ensure_running()
                        after = inspect()
                        if any(control['name'].strip().casefold() == expected for control in after):
                            result['verified'] = True
                            result['controls'] = after
                            break
            if (setting or step['value'].strip()) and not result.get('verified'):
                raise RuntimeError('Expected result could not be verified after input.')
            if not result.get('verified') and 'controls' not in result:
                raise RuntimeError('App state unavailable after input.')
            completed += 1
            checkpoint.completed = completed
            checkpoint.last_controls = result.get('controls')
            checkpoint.input_uncertain = False
            checkpoint.last_set_label=label if setting else ''
            checkpoint.last_set_digest=text_digest(step['value']) if setting else ''
            on_change(checkpoint)
        except PermissionError:
            raise
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
            recoverable=(getattr(error,'attempted',True) is False
                         or (checkpoint.input_uncertain and (setting or checkpoint.expected_after_input)))
            if recoverable and recoveries>0 and not stopped():
                progress(f'{app}: screen dobara dekhkar pichhle step ka result verify kar rahi hoon')
                wait(.25)
                return run_workflow(action,observe_or_act,stopped,wait,checkpoint,on_change=on_change,progress=progress,recoveries=recoveries-1)
            raise RuntimeError(f'{app}: {completed}/{len(steps)} steps complete. Step {number} ({step["label"]}): {error}') from error
    progress(f'{app}: {completed}/{len(steps)} — kaam verify ho gaya')
    return json.dumps({'app': app, 'steps_completed': completed, 'verified': True,
                       'result': steps[-1]['value']}, ensure_ascii=False)
