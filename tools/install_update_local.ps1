param([Parameter(Mandatory=$true)][string]$InstallDir)
$ErrorActionPreference='Stop'
$project=Split-Path -Parent $PSScriptRoot
$setup=Join-Path $project 'dist\Sweety-Setup-Lite.exe'
$metadata=Get-Content -LiteralPath ([IO.Path]::ChangeExtension($setup,'.json')) -Raw|ConvertFrom-Json
if($metadata.version -ne '1.0.2' -or $metadata.sha256 -ne (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant()){throw 'Verified 1.0.2 installer required'}
$target=(Resolve-Path -LiteralPath $InstallDir).Path
$exe=Join-Path $target 'Sweety-Assistant.exe'
if(-not (Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Explicit existing Sweety application directory required'}
$profile=Join-Path ([Environment]::GetFolderPath('UserProfile')) '.sweety'
$before=@{}
foreach($file in @(Get-ChildItem -LiteralPath $profile -File|Where-Object {$_.Name -eq 'settings.json' -or $_.Extension -eq '.dpapi'})){$before[$file.Name]=(Get-FileHash -LiteralPath $file.FullName).Hash}
foreach($process in @(Get-Process -Name Sweety-Assistant -ErrorAction SilentlyContinue|Where-Object {$_.Path -eq $exe})){
 foreach($worker in @(Get-CimInstance Win32_Process -Filter ('ParentProcessId = '+$process.Id)|Where-Object {$_.Name -in @('powershell.exe','whisper-cli.exe','llama-server.exe') -and $_.CommandLine -and $_.CommandLine.IndexOf($target,[StringComparison]::OrdinalIgnoreCase) -ge 0})){
  Stop-Process -Id $worker.ProcessId -Force
 }
 Stop-Process -Id $process.Id -Force
 $process.WaitForExit(5000)|Out-Null
}
$arguments=@('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="'+$target+'"'),'/TASKS=desktopicon,startup,wakeword',('/LOG="'+(Join-Path $project 'build\install-102.log')+'"'))
$installer=Start-Process -FilePath $setup -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
if($installer.ExitCode -notin @(0,3010)){throw ('Sweety installer failed: '+$installer.ExitCode)}
foreach($name in $before.Keys){if($before[$name] -ne (Get-FileHash -LiteralPath (Join-Path $profile $name)).Hash){throw ('Existing profile file changed during installation: '+$name)}}
$installedVersion=(Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
if($installedVersion -ne '1.0.2'){throw 'Installed EXE version mismatch'}
$settings=Get-Content -LiteralPath (Join-Path $profile 'settings.json') -Raw|ConvertFrom-Json
if(-not $settings.wake_word){throw 'Installed update preserved a disabled wake setting; enable Hey Sweety explicitly before mic test'}
Start-Process -FilePath $exe -ArgumentList '--background' -WorkingDirectory $target -WindowStyle Hidden|Out-Null
@{version=$installedVersion;profile_preserved=$true;background_started=$true;startup_requested=$true;wake_enabled=$true;restart_required=($installer.ExitCode -eq 3010)}|ConvertTo-Json
