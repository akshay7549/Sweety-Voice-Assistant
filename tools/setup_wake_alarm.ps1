param(
 [ValidateSet('Install','Status','Disable','Preview','Test','RemoveTest')][string]$Mode='Status',
 [ValidateRange(0,23)][int]$Hour=6,[ValidateRange(0,59)][int]$Minute=30,
 [string]$Text='', [ValidateRange(1,10)][int]$RepeatCount=5,
 [ValidateRange(90,600)][int]$TestDelaySeconds=150
)
$ErrorActionPreference='Stop'
$identity=[Security.Principal.WindowsIdentity]::GetCurrent();$sid=$identity.User.Value
$folder=Join-Path ([Environment]::GetFolderPath('UserProfile')) '.sweety\alarms'
$runtime=Join-Path $folder 'wake-alarm.ps1';$configPath=Join-Path $folder 'morning.json'
$taskName='Sweety Wake Alarm '+$sid;$testName='Sweety Wake Alarm Test '+$sid
$service=New-Object -ComObject Schedule.Service;$service.Connect();$tasks=$service.GetFolder('\')
function Existing($name){try{return $tasks.GetTask($name)}catch{return $null}}
function Owned($task){return $task -and $task.Definition.RegistrationInfo.Description.StartsWith('Sweety wake alarm v1;')}
function Install-Runtime {
 New-Item -ItemType Directory -Path $folder -Force|Out-Null
 $source=Join-Path (Split-Path -Parent $PSScriptRoot) 'windows\scripts\wake-alarm.ps1'
 Copy-Item -LiteralPath $source -Destination $runtime -Force
 if((Get-FileHash -LiteralPath $source).Hash -ne (Get-FileHash -LiteralPath $runtime).Hash){throw 'Alarm runtime copy verification failed'}
}
function Save-Config($path,$data){[IO.File]::WriteAllText($path,($data|ConvertTo-Json),[Text.UTF8Encoding]::new($false))}
function Register-Alarm($name,$path,$start,$daily) {
 $existing=Existing $name
 if($existing -and -not (Owned $existing)){throw 'Existing task is not owned by Sweety; no changes made'}
 $definition=$service.NewTask(0)
 $definition.RegistrationInfo.Author=$sid
 $definition.RegistrationInfo.Description='Sweety wake alarm v1; offline speech; current-user interactive session; wake enabled'
 $definition.Principal.UserId=$sid;$definition.Principal.LogonType=3;$definition.Principal.RunLevel=0
 $definition.Settings.Enabled=$true;$definition.Settings.WakeToRun=$true
 $definition.Settings.DisallowStartIfOnBatteries=$false;$definition.Settings.StopIfGoingOnBatteries=$false
 $definition.Settings.RunOnlyIfIdle=$false;$definition.Settings.RunOnlyIfNetworkAvailable=$false
 $definition.Settings.StartWhenAvailable=[bool]$daily;$definition.Settings.AllowDemandStart=$true
 $definition.Settings.MultipleInstances=2;$definition.Settings.ExecutionTimeLimit='PT3M'
 $definition.Settings.IdleSettings.StopOnIdleEnd=$false
 $trigger=$definition.Triggers.Create($(if($daily){2}else{1}))
 $trigger.StartBoundary=$start.ToString('yyyy-MM-ddTHH:mm:ss');$trigger.Enabled=$true
 if($daily){$trigger.DaysInterval=1}
 $action=$definition.Actions.Create(0)
 $action.Path=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
 $action.Arguments='-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "'+$runtime+'" -ConfigPath "'+$path+'"'
 $action.WorkingDirectory=$folder
 $registered=$tasks.RegisterTaskDefinition($name,$definition,6,$sid,$null,3,$null)
 if(-not $registered.Enabled -or -not $registered.Definition.Settings.WakeToRun){throw 'Wake alarm task verification failed'}
 return $registered
}
switch($Mode) {
 'Install' {
  if(-not $Text.Trim() -or $Text.Length -gt 200){throw 'Provide alarm text (1-200 characters)'}
  Install-Runtime
  Save-Config $configPath @{id='office-wakeup';mode='daily';text=$Text;repeat_count=$RepeatCount;time=('{0:D2}:{1:D2}' -f $Hour,$Minute);timezone=[TimeZoneInfo]::Local.Id;maximum_late_minutes=10}
  $next=(Get-Date).Date.AddHours($Hour).AddMinutes($Minute);if($next -le (Get-Date)){$next=$next.AddDays(1)}
  $task=Register-Alarm $taskName $configPath $next $true
  @{task=$taskName;enabled=$task.Enabled;wake_to_run=$task.Definition.Settings.WakeToRun;next_local=$task.NextRunTime.ToString('o');repeat_count=$RepeatCount;timezone=[TimeZoneInfo]::Local.Id;battery_allowed=$true;configuration=$configPath;cloud_required=$false}|ConvertTo-Json
 }
 'Status' {
  $task=Existing $taskName
  if(-not (Owned $task)){@{installed=$false}|ConvertTo-Json;break}
  $config=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8|ConvertFrom-Json
  @{installed=$true;task=$taskName;enabled=$task.Enabled;wake_to_run=$task.Definition.Settings.WakeToRun;next_local=$task.NextRunTime.ToString('o');time=$config.time;repeat_count=$config.repeat_count;text=$config.text;last_result=$task.LastTaskResult;last_run_local=$task.LastRunTime.ToString('o');catch_up_enabled=$task.Definition.Settings.StartWhenAvailable;maximum_late_minutes=$config.maximum_late_minutes;state=$task.State;timezone=$config.timezone}|ConvertTo-Json
 }
 'Disable' {$task=Existing $taskName;if(Owned $task){$task.Enabled=$false};@{disabled=[bool]$task}|ConvertTo-Json}
 'Preview' {
  Install-Runtime
  $config=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8|ConvertFrom-Json
  $path=Join-Path $folder 'preview.json'
  Save-Config $path @{id='preview';mode='once';text=$config.text;repeat_count=1}
  $arguments='-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File "'+$runtime+'" -ConfigPath "'+$path+'"'
  $preview=Start-Process -FilePath (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe') -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
  Get-Content -LiteralPath (Join-Path $folder 'preview-last-run.json') -Raw -Encoding UTF8
  if($preview.ExitCode -ne 0){throw 'Alarm speech preview failed'}
 }
 'Test' {
  Install-Runtime
  $config=Get-Content -LiteralPath $configPath -Raw -Encoding UTF8|ConvertFrom-Json
  $path=Join-Path $folder 'wake-test.json'
  Save-Config $path @{id='wake-test';mode='once';text=$config.text;repeat_count=[int]$config.repeat_count}
  $next=(Get-Date).AddSeconds($TestDelaySeconds)
  $task=Register-Alarm $testName $path $next $false
  @{task=$testName;due_local=$task.NextRunTime.ToString('o');wake_to_run=$task.Definition.Settings.WakeToRun;state_path=(Join-Path $folder 'wake-test-last-run.json')}|ConvertTo-Json
 }
 'RemoveTest' {$task=Existing $testName;if(Owned $task){$tasks.DeleteTask($testName,0)};@{test_removed=$true}|ConvertTo-Json}
}
