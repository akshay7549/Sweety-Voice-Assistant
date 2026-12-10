param([switch]$SkipAppBuild,[switch]$ReuseStaging,[switch]$GitHubRelease)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($ReuseStaging -and -not $SkipAppBuild) { throw 'Use -ReuseStaging with -SkipAppBuild only for installer-script-only changes.' }
if (-not $SkipAppBuild) { & .\build-windows.ps1 -PackageOnly }
$builderArgs=@('tools/build_installer.py')
if ($ReuseStaging) { $builderArgs+='--reuse-staging' }
if ($GitHubRelease) { $builderArgs+='--github-release' }
try {
    $ErrorActionPreference='Continue'
    & .\.venv\Scripts\python.exe @builderArgs
    $installerExit=$LASTEXITCODE
} finally { $ErrorActionPreference='Stop' }
if ($installerExit -ne 0) { throw 'Sweety installer build failed.' }
Write-Host 'Ready: dist/Sweety-Setup.exe'
