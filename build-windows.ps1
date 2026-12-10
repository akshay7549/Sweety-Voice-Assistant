param([switch]$PackageOnly)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
try {
    # PyInstaller writes progress to stderr even when the build succeeds.
    $ErrorActionPreference = 'Continue'
    & '.\.venv\Scripts\python.exe' -m PyInstaller --noconfirm --onedir --windowed --name Sweety-Assistant --distpath build/packaged-windows --icon windows/assets/sweety.ico --version-file windows/version_info.txt --paths windows --paths vendor --add-data 'windows/scripts;max_assistant/scripts' --add-data 'windows/assets;max_assistant/assets' --additional-hooks-dir windows/hooks --copy-metadata webrtcvad-wheels --hidden-import _webrtcvad --collect-all tzdata --collect-all cryptography --collect-all google.genai --collect-all comtypes --collect-all pycaw --collect-all playwright --collect-all greenlet --collect-all pyee windows/main.py
    $buildExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = 'Stop'
}
if ($buildExit -ne 0) { throw 'EXE build failed; see PyInstaller output above.' }
if ($PackageOnly) { return }
# Preserve the install directory itself: Explorer/launchers may hold it as a working directory.
# Quit Max before building so its executable/DLLs can be replaced.
New-Item -ItemType Directory -Force -Path 'dist/windows/Sweety-Assistant' | Out-Null
Copy-Item -Path 'build/packaged-windows/Sweety-Assistant/*' -Destination 'dist/windows/Sweety-Assistant' -Recurse -Force
if (Test-Path -LiteralPath 'runtime/speech/ggml-base.bin') {
    New-Item -ItemType Directory -Force -Path 'dist/windows/Sweety-Assistant/speech' | Out-Null
    Copy-Item -Path 'runtime/speech/*' -Destination 'dist/windows/Sweety-Assistant/speech' -Recurse -Force
}
if (Test-Path -LiteralPath 'runtime/brain/assistant.gguf') {
    New-Item -ItemType Directory -Force -Path 'dist/windows/Sweety-Assistant/brain' | Out-Null
    Copy-Item -Path 'runtime/brain/*' -Destination 'dist/windows/Sweety-Assistant/brain' -Recurse -Force
}
Write-Host 'Windows app ready: dist/windows/Sweety-Assistant/Sweety-Assistant.exe. Keep its _internal folder beside it.'


