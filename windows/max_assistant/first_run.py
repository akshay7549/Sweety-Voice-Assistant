"""Initialize a fresh user's install without importing another machine's profile."""
from pathlib import Path
from .core import Store


def initialize(directory, *, enable_wake=False, workspace=None):
    directory=Path(directory)
    if (directory/'settings.json').exists():
        return {'created':False,'existing_profile_preserved':True}
    if workspace is None:
        from .folder_navigation import known_folders
        documents=known_folders().get('Documents',Path.home()/'Documents')
        workspace=documents/'SweetyWorkspace'
    workspace=Path(workspace)
    try:workspace.mkdir(parents=True,exist_ok=True)
    except OSError:
        workspace=directory/'Workspace';workspace.mkdir(parents=True,exist_ok=True)
    store=Store(directory)
    store.data.update(assistant_name='Sweety',file_root=str(workspace),wake_word=bool(enable_wake),
                      background_mode=True,speech_backend='auto',speech_language='auto',
                      recognition_language='',live_on_wake=False)
    store.save()
    return {'created':True,'existing_profile_preserved':False}
