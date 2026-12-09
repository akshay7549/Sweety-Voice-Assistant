import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from max_assistant.core import Action, Store, parse_command
from max_assistant.folder_navigation import THIS_PC, resolve_folder
from max_assistant.device_tools import decode
from max_assistant.task_executor import TaskExecutor


class FolderNavigation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.desktop = self.root / 'Redirected Desktop'
        self.downloads = self.root / 'Downloads'
        self.workspace = self.root / 'workspace'
        for path in (self.desktop, self.downloads, self.workspace): path.mkdir()
        self.known = {'Desktop': self.desktop, 'Downloads': self.downloads}

    def test_drive_and_taskbar_commands_route_to_folder_not_app(self):
        cases = {'D drive kholo': 'D:\\', 'डी ड्राइव खोलो': 'D:\\', 'open drive E': 'E:\\',
                 'taskbar se Downloads kholo': 'Downloads', 'File Explorer kholo': 'This PC',
                 'Desktop folder kholo': 'Desktop', 'open folder My Project': 'My Project',
                 'open "C:\\My Project"': 'C:\\My Project', 'Downloads खोलो': 'Downloads'}
        for command, target in cases.items():
            with self.subTest(command=command):
                self.assertEqual(parse_command(command), Action('open_folder', {'path': target}))
        self.assertEqual(parse_command('Chrome kholo').kind, 'open_app')
        self.assertNotEqual(parse_command('D drive mat kholo'), Action('open_folder', {'path': 'D:\\'}))

    def test_known_folder_uses_redirected_windows_path(self):
        with patch('max_assistant.folder_navigation.known_folders', return_value=self.known):
            self.assertEqual(resolve_folder('Desktop', self.workspace), str(self.desktop.resolve()))
            self.assertEqual(resolve_folder('This PC', self.workspace), THIS_PC)

    def test_named_folder_and_absolute_path_with_spaces(self):
        project = self.desktop / 'My Project'
        project.mkdir()
        with patch('max_assistant.folder_navigation.known_folders', return_value=self.known):
            for value in ('My Project', 'Desktop\\My Project', str(project)):
                self.assertEqual(resolve_folder(value, self.workspace), str(project.resolve()))

    def test_ambiguous_missing_and_file_targets_do_not_launch(self):
        for folder in (self.desktop, self.downloads): (folder / 'Reports').mkdir()
        document = self.desktop / 'note.txt'; document.write_text('test')
        with patch('max_assistant.folder_navigation.known_folders', return_value=self.known):
            for value in ('Reports', 'Missing', str(document), '..\\folder', 'https://example.com', '\\\\host\\share'):
                with self.subTest(value=value), self.assertRaises(ValueError): resolve_folder(value, self.workspace)

    def test_executor_dispatch_is_exact_and_respects_stop(self):
        store = Store(self.root / 'profile'); store.data['file_root'] = str(self.workspace)
        stop = threading.Event(); executor = TaskExecutor(store, stop)
        action = decode('open_folder', {'path': 'Downloads'})
        with patch('max_assistant.folder_navigation.open_folder', return_value=json.dumps({'verified':True,'path':str(self.downloads)})) as launch:
            self.assertTrue(json.loads(executor.execute(action))['verified'])
            self.assertEqual(launch.call_args.args[:2], ('Downloads', self.workspace))
            stop.set()
            with self.assertRaises(RuntimeError): executor.execute(action)
            self.assertEqual(launch.call_count, 1)

    def test_cancellation_stops_before_shell_navigation(self):
        from max_assistant.folder_navigation import open_folder
        with patch('max_assistant.platform_windows.powershell') as shell:
            with self.assertRaises(RuntimeError): open_folder('Desktop', self.workspace, lambda: True)
            shell.assert_not_called()

    def test_unverified_shell_location_is_not_reported_as_success(self):
        from max_assistant.folder_navigation import open_folder
        with patch('max_assistant.folder_navigation.known_folders', return_value=self.known), \
             patch('max_assistant.platform_windows.powershell', return_value=json.dumps({'verified': True, 'path': 'C:\\wrong', 'hwnd': 1})):
            with self.assertRaises(RuntimeError): open_folder('Desktop', self.workspace)
