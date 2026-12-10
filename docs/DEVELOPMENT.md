# Develop and build on Windows

## Prerequisites

Windows 10/11 Intel/AMD x64, Python 3.14 with Tkinter and the Python launcher, Git, and internet access for initial dependencies/models. Chrome is required for Chrome integration tests. Enough free memory/disk is needed for the local model and build staging.

## Source setup

```powershell
git clone https://github.com/akshay7549/Sweety-Voice-Assistant.git
cd Sweety-Voice-Assistant
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup-windows.ps1
.\.venv\Scripts\python.exe tools\setup_offline_speech.py
.\.venv\Scripts\python.exe tools\setup_conversation.py
.\Start-Sweety.cmd
```

The two setup helpers download model/runtime artifacts, verify checksums and preserve dependency notices. Model binaries, caches and virtual environments are not committed. Set your own optional Gemini key through the local app. Source startup does not require reusing the author's profile.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s windows/tests -v
```

See [TESTING.md](TESTING.md) for native app tests and their scope.

## Build the application folder

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-windows.ps1
```

Output: `dist/windows/Sweety-Assistant/Sweety-Assistant.exe`. Transfer the entire application folder, including `_internal`, `speech` and `brain` where included. Copying this application EXE alone is insufficient.

## Build the single-file installer

Install official Inno Setup 7. Place the official Microsoft Visual C++ x64 Redistributable at `.tools/VC_redist.x64.exe`. The builder validates the Microsoft signature and runtime versions. After the full app-folder build above:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\build-installer.ps1 -SkipAppBuild
```

The default builder expects the compiler under the current user's `Programs/Inno Setup 7` directory; `tools/build_installer.py` accepts an explicit `--compiler` path. Speech and conversation runtimes must be present under the Windows distribution directory. Output is `dist/Sweety-Setup.exe` with metadata/checksum files.

For GitHub Releases, run `build-installer.ps1 -SkipAppBuild -ReuseStaging -GitHubRelease` after the standard installer build. This uses the same verified payload and emits a setup EXE plus data slices smaller than the per-asset upload limit. Preserve all original slice filenames. The distributed release provides the full application through this layout.

Branding assets are `windows/assets/sweety.ico` (multi-size Windows icon), `windows/assets/sweety.png` (app header) and `docs/assets/sweety-logo.png` (approved source artwork). EXE version resources are in `windows/version_info.txt`; keep installer and application versions in sync when releasing.

## Repository layout

```text
windows/main.py             Entry point
windows/max_assistant/      Voice, planner, UI and integration modules
windows/scripts/            Native Windows helpers
windows/tests/              Regression suite
tools/                      Dependency setup, native checks and packaging
installer/                  Inno Setup script and notices
docs/                       User/developer guides and architecture
SOURCE-MANIFEST.json        Clean source file hashes
```

Local profile data belongs outside version control. Do not commit keys, accounts, recorded audio, chat databases, downloaded models or installed application folders.
