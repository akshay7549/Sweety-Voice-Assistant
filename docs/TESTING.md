# Validation and limitations

## Recorded Windows build baseline

The 9 December 2026 Windows installer payload passed:

- 269 regression tests using the local Windows dependency environment.
- Fresh isolated profile initialization without bundled personal contacts/keys.
- Frozen dependency, speech-activity detector, Windows control and timezone checks.
- Bundled offline speech and conversation runtime availability checks.
- Generated local Chrome form navigation, fill/submission, ambiguity and stop checks.
- Installer size/SHA-256 verification.

These are release-development checks, not a clean VM or every-laptop certification. Tests involving external services generally use mocks or isolated fixtures. The normal installed app/profile was not replaced by the last release-verification run.

## Run the suite

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s windows/tests -v
```

## Native optional checks

`tools/test_app_workflow_windows.py` tests native Calculator 2+3 with an interrupted read step and explicit checkpoint recovery. `tools/test_app_dialog_workflow_windows.py` tests a disposable editor/dialog and saved text. They can take `--worker-exe` to use a packaged native control worker. See each script before running; native checks temporarily open their own apps/windows.

Other `tools/test_*_windows.py` helpers exercise Chrome tabs/media, reminders, volume and speech filtering using isolated local data. They do not prove arbitrary websites or third-party accounts will work.

## Still requires target-system testing

Real microphone/wake-word accuracy, background playback, installed app layouts, notification access, WhatsApp accessibility, account connections, hardware brightness and elevated windows. Emotion cues remain tentative. Anti-replay/biometric owner identification is not verified. Exact wake-from-sleep alarm timing is unverified.
