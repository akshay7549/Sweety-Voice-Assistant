$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.venv\Scripts\python.exe')) {
    py -3.14 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.14 from python.org, then run setup again.' }
}
try {
    # Windows PowerShell can turn a successful pip stderr notice into a terminating error.
    $ErrorActionPreference = 'Continue'
    & '.\.venv\Scripts\python.exe' -m pip install --disable-pip-version-check -r windows\requirements-lock.txt
    $dependencyExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = 'Stop'
}
if ($dependencyExit -ne 0) { throw 'Dependency installation failed.' }
Write-Host 'Ready. Run Start-Sweety.cmd.'
