import json,sys,tempfile,threading,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from max_assistant.chrome_tabs import choose_window,ChromeTabError
from max_assistant.core import Action,Store,parse_command
from max_assistant.task_executor import TaskExecutor
from max_assistant.browser_workspace import BrowserWorkspace


class ChromeTabs(unittest.TestCase):
    def test_spoken_close_targets_tab_not_app(self):
        for phrase,tab in [('Chrome ka tab band kardo',''),('close current tab',''),('tab 2 band kar do','2'),('close browser tab 3','3'),('YouTube wala tab band karo','YouTube'),('close Wikipedia tab','Wikipedia'),('क्रोम का टैब बंद करो','')]:
            with self.subTest(phrase=phrase):self.assertEqual(parse_command(phrase),Action('browser_close_tab',{'tab':tab}))

    def test_window_identity_and_multiple_windows(self):
        first=dict(hwnd=1,pid=10,created=1.,foreground=False)
        second=dict(hwnd=2,pid=20,created=2.,foreground=True)
        self.assertIs(choose_window([first,second],first),first)
        self.assertIs(choose_window([first,second]),second)
        with self.assertRaises(ChromeTabError):choose_window([first,dict(second,foreground=False)])
        with self.assertRaises(ChromeTabError):choose_window([first,second],dict(first,created=3.))

    def executor(self,directory):
        store=Store(Path(directory));store.data['file_root']=directory
        return TaskExecutor(store,threading.Event())

    def test_native_close_never_launches_blank_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            executor=self.executor(directory)
            with patch('max_assistant.chrome_tabs.tab_action',return_value={'verified':True,'tab_closed':True,'profile_matches':False}) as native:
                result=json.loads(executor.execute(Action('browser_close_tab',{'tab':''}),window_target={'hwnd':7}))
            self.assertTrue(result['verified']);self.assertIsNone(executor.browser)
            self.assertEqual(native.call_args.kwargs['preferred'],{'hwnd':7})

    def test_uncertain_close_and_numeric_selector_never_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            executor=self.executor(directory)
            executor.browser=NS(closed=threading.Event(),headless=False,directory=directory,call=Mock())
            for tab,attempted in [('',True),('2',False)]:
                with patch('max_assistant.chrome_tabs.tab_action',side_effect=ChromeTabError('uncertain',attempted=attempted,profile_matches=True)):
                    with self.assertRaises(ChromeTabError):executor.execute(Action('browser_close_tab',{'tab':tab}))
            executor.browser.call.assert_not_called()
    def test_normal_chrome_tab_is_read_without_opening_another_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            executor=self.executor(directory)
            with patch('max_assistant.chrome_tabs.tab_action',return_value={'verified':True,'text':'Selected page only','profile_matches':False}) as native:
                result=json.loads(executor.execute(Action('browser_read_tab',{'tab':'Example'})))
            self.assertEqual(result['text'],'Selected page only')
            self.assertEqual(native.call_args.args,('read','Example'))
            self.assertIsNone(executor.browser)

    def test_headless_context_never_touches_native_tabs(self):
        with tempfile.TemporaryDirectory() as directory:
            executor=self.executor(directory)
            executor.browser=NS(closed=threading.Event(),headless=True,call=Mock(return_value={'verified':True}))
            with patch('max_assistant.chrome_tabs.tab_action') as native:executor.execute(Action('browser_close_tab',{'tab':'2'}))
            native.assert_not_called();executor.browser.call.assert_called_once()

    def test_duplicate_titles_selected_by_visibility(self):
        browser=BrowserWorkspace('.',threading.Event());first=Mock();second=Mock()
        for page in (first,second):page.is_closed.return_value=False;page.title.return_value='Same title'
        first.evaluate.return_value=False;second.evaluate.return_value=True
        browser.context=NS(pages=[first,second]);browser._select_tab();self.assertIs(browser.page,second)

    def test_unsaved_dialog_never_triggers_second_close(self):
        browser=BrowserWorkspace('.',threading.Event());page=Mock()
        page.is_closed.return_value=False;page.wait_for_event.side_effect=TimeoutError();browser.page=page
        with self.assertRaisesRegex(RuntimeError,'Unsaved'):browser._close_tab({'cancel':threading.Event()})
        page.close.assert_called_once_with(run_before_unload=True)


if __name__=='__main__':unittest.main()
