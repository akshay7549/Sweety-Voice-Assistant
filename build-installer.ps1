param([switch]$SkipAppBuild,[switch]$ReuseStaging,[switch]$GitHubRelease,[switch]$Lite)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if ($ReuseStaging -and -not $SkipAppBuild) { throw 'Use -ReuseStaging with -SkipAppBuild only for installer-script-only changes.' }
if (-not $SkipAppBuild) { & .\build-windows.ps1 -PackageOnly }
$builderArgs=@('tools/build_installer.py')
if ($ReuseStaging) { $builderArgs+='--reuse-staging' }
if ($GitHubRelease) { $builderArgs+='--github-release' }
if ($Lite) { $builderArgs+='--lite' }
try {
    $ErrorActionPreference='Continue'
    & .\.venv\Scripts\python.exe @builderArgs
    $installerExit=$LASTEXITCODE
} finally { $ErrorActionPreference='Stop' }
if ($installerExit -ne 0) { throw 'Sweety installer build failed.' }
$outputFolder=if($GitHubRelease){'dist/github-release'}else{'dist'}
$setupName=if($Lite){'Sweety-Setup-Lite.exe'}else{'Sweety-Setup.exe'}
Write-Host ('Ready: '+$outputFolder+'/'+$setupName)
