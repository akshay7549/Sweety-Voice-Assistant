$ErrorActionPreference='Stop'
$sweetyStartupProject=Split-Path -Path $PSScriptRoot -Parent
Set-Location -LiteralPath $sweetyStartupProject
& (Join-Path $PSScriptRoot 'install-local.ps1') -EnableWakeWord -StartWithWindows
$sweetyStartupExe=(Resolve-Path -LiteralPath 'dist/windows/Sweety-Assistant/Sweety-Assistant.exe').Path
$sweetyStartupReport=Join-Path ([Environment]::GetFolderPath('UserProfile')) '.sweety\startup-status.json'
$sweetyStartupState=Get-Content -LiteralPath $sweetyStartupReport -Raw | ConvertFrom-Json
if (-not $sweetyStartupState.enabled -or $sweetyStartupState.engine -ne 'logon task') { throw 'Sign-in startup task verification failed' }
$sweetyStartupRunning=@(Get-Process -Name Sweety-Assistant -ErrorAction SilentlyContinue | Where-Object {$_.Path -eq $sweetyStartupExe})
if($sweetyStartupRunning.Count -eq 0){Start-Process -FilePath $sweetyStartupExe -ArgumentList '--background' -WorkingDirectory (Split-Path $sweetyStartupExe -Parent) -WindowStyle Hidden}
[ordered]@{startup_task_verified=$true;arguments='--background';delay_seconds=5;wake_enabled=$true;starts_after='Windows user sign-in';reboot_test_performed=$false}|ConvertTo-Json
