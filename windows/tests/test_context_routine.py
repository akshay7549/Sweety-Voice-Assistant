import json,sys,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Store,parse_command
from max_assistant.task_context import NavigationContext
from max_assistant.work_routine import WorkRoutine,validate_steps
from max_assistant.task_executor import TaskExecutor
from max_assistant.platform_windows import AppWindowNotFound


class ContextRoutine(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.store=Store(self.root/'profile')
        self.store.data['file_root']=str(self.root)
        self.store.data['work_routine']=[{'kind':'app','value':'notepad'},{'kind':'folder','value':'Documents'}]
        self.app=Mock(return_value={'verified':True});self.folder=Mock(return_value={'verified':True})
        self.routine=WorkRoutine(self.store,self.app,self.folder)

    def test_context_commands_and_routine_trigger(self):
        for text,kind in [('is file ko kholo','context_navigation'),('pichle folder mein jao','context_navigation'),
                          ('parent folder kholo','context_navigation'),('kaam shuru karo','run_work_routine'),
                          ('routine jaari rakho','resume_work_routine')]:
            self.assertEqual(parse_command(text).kind,kind)

    def test_previous_folder_tracks_stack_without_toggling(self):
        context=NavigationContext()
        with self.assertRaises(ValueError):context.previous()
        for name in ('A','B','C'):context.visit(self.root/name)
        self.assertEqual(Path(context.previous()).name,'B')
        context.confirm_previous(context.previous())
        self.assertEqual(Path(context.previous()).name,'A')
        context.confirm_previous(context.previous())
        with self.assertRaises(ValueError):context.previous()
        context.visit(self.root/'D');self.assertEqual(Path(context.previous()).name,'A')

    def test_context_selected_file_requires_actual_selection_and_verified_preview(self):
        file=self.root/'note.txt';file.write_text('context fixture')
        preview=Mock(side_effect=lambda path,digest,cancelled:{'visible':True,'sha256':digest})
        executor=TaskExecutor(self.store,threading.Event(),preview=preview,selection=lambda:{'path':str(file),'folder':False})
        from max_assistant.core import Action
        result=json.loads(executor.execute(Action('context_navigation',{'operation':'open_selection'})))
        self.assertTrue(result['verified']);preview.assert_called_once()
        executor.selection=lambda:None
        with self.assertRaises(ValueError):executor.execute(Action('context_navigation',{'operation':'open_selection'}))
        self.assertEqual(preview.call_count,1)

    def test_routine_runs_only_configured_steps_and_deduplicates(self):
        result=self.routine.run()
        self.assertTrue(result['verified'])
        self.app.assert_called_once();self.folder.assert_called_once()
        self.assertEqual(validate_steps([{'kind':'app','value':'chrome'},{'kind':'app','value':'Chrome'}]),[{'kind':'app','value':'chrome'}])

    def test_missing_or_unsafe_configuration_never_launches(self):
        for steps in ([],[{'kind':'shell','value':'anything'}],[{'kind':'app','value':'C:\\tool.exe'}],
                      [{'kind':'app','value':'edge'}],[{'kind':'folder','value':'x\ny'}]):
            self.store.data['work_routine']=steps
            with self.subTest(steps=steps),self.assertRaises(ValueError):self.routine.run()
        self.app.assert_not_called();self.folder.assert_not_called()

    def test_routine_resume_skips_completed_steps(self):
        self.folder.side_effect=RuntimeError('folder temporarily unavailable')
        with self.assertRaises(RuntimeError):self.routine.run()
        self.assertEqual(self.routine.pending['index'],1)
        self.folder.side_effect=None
        self.assertTrue(self.routine.run(resume=True)['verified'])
        self.app.assert_called_once();self.assertEqual(self.folder.call_count,2)

    def test_uncertain_app_launch_is_not_relaunched_on_resume(self):
        self.store.data['work_routine']=[{'kind':'app','value':'notepad'}]
        self.app.side_effect=RuntimeError('launch verification pending')
        with self.assertRaises(RuntimeError):self.routine.run()
        with self.assertRaises(RuntimeError):self.routine.run(resume=True)
        self.assertTrue(self.app.call_args_list[0].args[1]);self.assertFalse(self.app.call_args_list[1].args[1])

    def test_routine_changes_and_permission_revocation_stop_continuation(self):
        self.folder.side_effect=RuntimeError('unavailable')
        with self.assertRaises(RuntimeError):self.routine.run()
        self.store.data['work_routine']=[{'kind':'folder','value':'Downloads'}]
        with self.assertRaises(ValueError):self.routine.run(resume=True)
        self.assertIsNone(self.routine.pending)
        self.store.data['permissions']['files']=False
        with self.assertRaises(PermissionError):self.routine.run()

    def test_cancelled_routine_does_not_start_steps(self):
        with self.assertRaises(RuntimeError):self.routine.run(cancelled=lambda:True)
        self.app.assert_not_called();self.folder.assert_not_called();self.assertIsNone(self.routine.pending)

    def test_app_runner_reuses_existing_window(self):
        actions=Mock();actions.focus_app.return_value={'hwnd':7}
        executor=TaskExecutor(self.store,threading.Event(),actions=actions)
        self.assertTrue(executor.routine_app('notepad',True,lambda:False)['verified'])
        actions.execute.assert_not_called()

    def test_app_runner_does_not_repeat_uncertain_launch(self):
        actions=Mock();actions.focus_app.side_effect=AppWindowNotFound('not available')
        executor=TaskExecutor(self.store,threading.Event(),actions=actions)
        with self.assertRaises(AppWindowNotFound):executor.routine_app('notepad',True,lambda:False)
        with self.assertRaises(AppWindowNotFound):executor.routine_app('notepad',False,lambda:False)
        actions.execute.assert_called_once()

    def test_old_progress_timer_does_not_clear_new_task(self):
        from max_assistant.app import App
        app=App.__new__(App);app.closed=False;app.panel=Mock();app.status=Mock();app.root=Mock()
        app.ui=lambda callback:callback()
        app.update_task_progress('1/1 Routine ready')
        old=app.root.after.call_args.args[1]
        app.update_task_progress('1/2 New task working')
        count=app.panel.set_progress.call_count
        old();self.assertEqual(app.panel.set_progress.call_count,count)
        app.update_task_progress('2/2 Routine ready')
        app.root.after.call_args.args[1]()
        app.panel.set_progress.assert_called_with('')


if __name__=='__main__':unittest.main()
