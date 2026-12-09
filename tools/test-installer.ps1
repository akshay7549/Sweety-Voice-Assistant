$ErrorActionPreference='Stop'
$project=Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $project
$setup=Join-Path $project 'dist\Sweety-Setup.exe'
if (-not (Test-Path -LiteralPath $setup)) { throw 'Build Sweety-Setup.exe first.' }
$registry='HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B50E142-301B-44EC-BC63-D504278DA21D}_is1'
if (Test-Path -LiteralPath $registry) { throw 'A production Inno installation already exists; use a separate Windows test account.' }
$tag=[guid]::NewGuid().ToString('N').Substring(0,8)
$programs=[IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs'))
$qa=[IO.Path]::GetFullPath((Join-Path $programs ('Sweety-QA-'+$tag)))
if (-not $qa.StartsWith(($programs+[IO.Path]::DirectorySeparatorChar+'Sweety-QA-'),[StringComparison]::OrdinalIgnoreCase)) { throw 'Invalid QA root' }
New-Item -ItemType Directory -Path $qa | Out-Null
[IO.File]::WriteAllText((Join-Path $qa '.sweety-installer-qa'),'Sweety installer QA')
$app=Join-Path $qa 'App'
$profile=Join-Path $qa 'Profile'
$installedExe=Join-Path $app 'Sweety-Assistant.exe'
$portableExe=Join-Path $project 'dist\windows\Sweety-Assistant\Sweety-Assistant.exe'
$normalProfile=Join-Path ([Environment]::GetFolderPath('UserProfile')) '.sweety'
$normalSettings=Join-Path $normalProfile 'settings.json'
if (-not (Test-Path -LiteralPath $normalSettings)) { throw 'This host check requires an existing profile to prove preservation; use a clean VM for first-owner installation.' }
$normalHash=(Get-FileHash -LiteralPath $normalSettings).Hash
$shortcutState=@{}
foreach ($folder in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Startup'))) {
    $path=Join-Path $folder 'Sweety Assistant.lnk'
    $shortcutState[$path]=if (Test-Path -LiteralPath $path) { [IO.File]::ReadAllBytes($path) } else { $null }
}
$group='Sweety'
$groupPath=Join-Path ([Environment]::GetFolderPath('Programs')) $group
if (Test-Path -LiteralPath $groupPath) { throw 'Existing Sweety Start menu group found. Use a separate Windows test account.' }
$wasRunning=@(Get-Process -Name Sweety-Assistant -ErrorAction SilentlyContinue | Where-Object Path -eq $portableExe).Count -gt 0
$report=[ordered]@{installed=$false;payload_integrity=$false;fresh_profile=$false;frozen_health=$false;native_speech=$false;native_brain=$false;background_launch=$false;shortcut=$false;uninstalled=$false;personal_data_preserved=$false}
function Stop-ExactApp([string]$target) {
    foreach ($process in @(Get-Process -Name Sweety-Assistant -ErrorAction SilentlyContinue | Where-Object Path -eq $target)) {
        $ownedFolder=Split-Path -Path $target -Parent
        $workers=@(Get-CimInstance Win32_Process -Filter ('ParentProcessId = '+$process.Id) | Where-Object {
            $_.Name -in @('powershell.exe','whisper-cli.exe','llama-server.exe') -and $_.CommandLine -and
            $_.CommandLine.IndexOf($ownedFolder,[StringComparison]::OrdinalIgnoreCase) -ge 0
        })
        foreach ($worker in $workers) { Stop-Process -Id $worker.ProcessId -Force }
        # Do not kill arbitrary Chrome/editor children that the owner may still use.
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit(5000) | Out-Null
    }
}
function Uninstall-TestApp {
    $uninstaller=Join-Path $app 'unins000.exe'
    if (Test-Path -LiteralPath $uninstaller) {
        $log=Join-Path $project 'build\installer-qa-uninstall.log'
        $process=Start-Process -FilePath $uninstaller -ArgumentList ('/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="'+$log+'"') -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw ('Uninstall test failed: '+$process.ExitCode) }
    }
}
try {
    if ($wasRunning) { Stop-ExactApp $portableExe }
    $log=Join-Path $project 'build\installer-qa-install.log'
    $arguments='/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /TASKS="" /MERGETASKS="!desktopicon,!startup,!wakeword" /GROUP="'+$group+'" /DIR="'+$app+'" /LOG="'+$log+'"'
    $process=Start-Process -FilePath $setup -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw ('Installer test failed: '+$process.ExitCode+'. See build/installer-qa-install.log') }
    if (-not (Test-Path -LiteralPath $installedExe)) { throw 'Installed EXE missing' }
    $report.installed=$true
    $verify=@'
import hashlib,json,sys
from pathlib import Path
root=Path(sys.argv[1]).resolve()
manifest=json.loads((root/'PAYLOAD-MANIFEST.json').read_text())
count=0
for relative,meta in manifest['files'].items():
    if relative.startswith('redist/'):continue
    target=root/(relative[4:] if relative.startswith('app/') else relative)
    assert target.resolve().is_relative_to(root),relative
    assert target.is_file() and target.stat().st_size==meta['bytes'],relative
    with target.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==meta['sha256'],relative
    count+=1
print('Verified installed payload file hashes:',count)
'@
    $verify | & .\.venv\Scripts\python.exe - $app
    if ($LASTEXITCODE -ne 0) { throw 'Installed payload integrity check failed' }
    $report.payload_integrity=$true
    if ((Get-FileHash -LiteralPath $normalSettings).Hash -ne $normalHash) { throw 'Existing personal settings changed' }
    $process=Start-Process -FilePath $installedExe -ArgumentList ('--initialize-profile --profile-dir "'+$profile+'"') -WorkingDirectory $app -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw 'Fresh profile initialization failed' }
    $fresh=Get-Content -LiteralPath (Join-Path $profile 'settings.json') -Raw | ConvertFrom-Json
    if ($fresh.wake_word -or $fresh.live_on_wake -or $fresh.owner_name -or $fresh.work_routine.Count -ne 0) { throw 'Fresh profile contains unexpected settings' }
    foreach ($name in @('apps','contacts','tokens')) {
        if (@($fresh.$name.PSObject.Properties).Count -ne 0) { throw ('Personal '+$name+' data included') }
    }
    $report.fresh_profile=$true
    $health=Join-Path $project 'build\installer-qa-health.json'
    $process=Start-Process -FilePath $installedExe -ArgumentList ('--self-check --profile-dir "'+$profile+'" --diagnostics-file "'+$health+'"') -WorkingDirectory $app -WindowStyle Hidden -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw 'Installed frozen health check failed' }
    $status=Get-Content -LiteralPath $health -Raw | ConvertFrom-Json
    if (-not $status.ok -or -not $status.offline_speech_available -or -not $status.offline_brain_available -or $status.encrypted_key_loads) { throw 'Full runtime availability/isolation check failed' }
    $report.frozen_health=$true
    $whisper=Join-Path $app 'speech\Release\whisper-cli.exe'
    $process=Start-Process -FilePath $whisper -ArgumentList '--help' -WorkingDirectory (Split-Path $whisper -Parent) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $project 'build\installer-qa-speech-stdout.log') -RedirectStandardError (Join-Path $project 'build\installer-qa-speech-stderr.log') -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw ('Bundled speech runtime failed: '+$process.ExitCode) }
    $report.native_speech=$true
    $brain=Join-Path $app 'brain\llama-server.exe'
    $process=Start-Process -FilePath $brain -ArgumentList '--version' -WorkingDirectory (Split-Path $brain -Parent) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $project 'build\installer-qa-brain-stdout.log') -RedirectStandardError (Join-Path $project 'build\installer-qa-brain-stderr.log') -Wait -PassThru
    if ($process.ExitCode -ne 0) { throw ('Bundled AI runtime failed: '+$process.ExitCode) }
    $report.native_brain=$true
    $link=Join-Path $groupPath 'Sweety Assistant.lnk'
    $shell=New-Object -ComObject WScript.Shell
    if (-not (Test-Path -LiteralPath $link) -or $shell.CreateShortcut($link).TargetPath -ne $installedExe) { throw 'Start menu shortcut failed' }
    $report.shortcut=$true
    $process=Start-Process -FilePath $installedExe -ArgumentList ('--background --profile-dir "'+$profile+'"') -WorkingDirectory $app -WindowStyle Hidden -RedirectStandardOutput (Join-Path $project 'build\installer-qa-app-stdout.log') -RedirectStandardError (Join-Path $project 'build\installer-qa-app-stderr.log') -PassThru
    $deadline=[DateTime]::UtcNow.AddSeconds(25)
    while (-not (Test-Path -LiteralPath (Join-Path $profile 'activity.sqlite3')) -and [DateTime]::UtcNow -lt $deadline) {
        Start-Sleep -Milliseconds 200
        if ($process.HasExited) { throw 'Installed assistant exited during startup' }
    }
    if ($process.HasExited -or -not (Test-Path -LiteralPath (Join-Path $profile 'activity.sqlite3'))) { throw 'Installed assistant was not ready' }
    $report.background_launch=$true
    Stop-ExactApp $installedExe
    $marker=Join-Path $profile 'keep-user-data.txt';[IO.File]::WriteAllText($marker,'Preserve user data on uninstall')
    Uninstall-TestApp
    if (Test-Path -LiteralPath $installedExe) { throw 'Uninstall left application executable behind' }
    if (Test-Path -LiteralPath $registry) { throw 'Uninstall registry entry remained' }
    if (Test-Path -LiteralPath $groupPath) { throw 'Uninstall left its Start menu folder' }
    $report.uninstalled=$true
    if (-not (Test-Path -LiteralPath $marker) -or (Get-FileHash -LiteralPath $normalSettings).Hash -ne $normalHash) { throw 'Personal data preservation failed' }
    foreach ($path in $shortcutState.Keys) {
        if ($null -eq $shortcutState[$path]) {
            if (Test-Path -LiteralPath $path) { throw 'Unexpected Desktop/startup shortcut created by test' }
        } elseif (-not (Test-Path -LiteralPath $path) -or [Convert]::ToBase64String([IO.File]::ReadAllBytes($path)) -ne [Convert]::ToBase64String($shortcutState[$path])) { throw 'Existing shortcut changed' }
    }
    $report.personal_data_preserved=$true
    $report | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $project 'build\installer-qa-report.json') -Encoding UTF8
    $report | ConvertTo-Json
} finally {
    Stop-ExactApp $installedExe
    Uninstall-TestApp
    if ($wasRunning) {
        Start-Process -FilePath $portableExe -ArgumentList '--background' -WorkingDirectory (Split-Path $portableExe -Parent) -WindowStyle Hidden -RedirectStandardOutput (Join-Path $project 'build\installer-restored-app-stdout.log') -RedirectStandardError (Join-Path $project 'build\installer-restored-app-stderr.log') | Out-Null
    }
    $resolved=[IO.Path]::GetFullPath($qa)
    if ($resolved -ne $qa -or -not $resolved.StartsWith(($programs+[IO.Path]::DirectorySeparatorChar+'Sweety-QA-'),[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath (Join-Path $qa '.sweety-installer-qa'))) { throw 'Refusing unverified QA cleanup path' }
    Remove-Item -LiteralPath $qa -Recurse -Force
}
