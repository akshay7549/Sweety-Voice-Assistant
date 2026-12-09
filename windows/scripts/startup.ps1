$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$p=[Console]::In.ReadToEnd() | ConvertFrom-Json
if ($p.mode -notin @('enable','disable','status','cleanup')) { throw 'Unknown startup operation' }
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$name='Sweety Assistant '+$sid
$marker='Sweety personal assistant - current-user sign-in startup'
$shell=New-Object -ComObject WScript.Shell
$legacy=Test-Path -LiteralPath $p.link
if ($legacy) {
    $old=$shell.CreateShortcut($p.link)
    $owned=$old.TargetPath -eq $p.executable -or [IO.Path]::GetFileName($old.TargetPath) -eq 'Sweety-Assistant.exe'
    if (-not $owned -and $p.mode -ne 'status') { throw 'Unrelated startup shortcut was not modified.' }
}
$service=New-Object -ComObject Schedule.Service
$service.Connect()
$folder=$service.GetFolder('\')
$existing=$null
try { $existing=$folder.GetTask($name) } catch { }
if ($existing -and $existing.Definition.RegistrationInfo.Description -ne $marker) { throw 'Unrelated scheduled task was not modified.' }
if ($p.mode -eq 'status') {
    @{enabled=[bool](($existing -and $existing.Enabled) -or $legacy);engine=$(if($existing){'logon task'}else{'startup folder'})} | ConvertTo-Json -Compress
    return
}
if ($p.mode -in @('disable','cleanup')) {
    if ($existing -and $existing.Definition.Actions.Item(1).Path -ne $p.executable) {
        if ($p.mode -eq 'cleanup') { @{enabled=$true;engine='other Sweety installation'} | ConvertTo-Json -Compress;return }
        throw 'Startup belongs to another Sweety installation; open that copy to disable it.'
    }
    if ($existing) { $folder.DeleteTask($name,0) }
    if ($legacy -and $old.TargetPath -eq $p.executable) { Remove-Item -LiteralPath $p.link }
    @{enabled=$false;engine='disabled'} | ConvertTo-Json -Compress
    return
}
if (-not (Test-Path -LiteralPath $p.executable -PathType Leaf)) { throw 'Sweety executable does not exist.' }
$definition=$service.NewTask(0)
$definition.RegistrationInfo.Description=$marker
$definition.Principal.UserId=$sid
$definition.Principal.LogonType=3 # InteractiveToken: only this signed-in user, no saved password.
$definition.Principal.RunLevel=0 # Least privilege, never administrator/SYSTEM.
$trigger=$definition.Triggers.Create(9) # Logon trigger, not Explorer StartupFolder delay.
$trigger.UserId=$sid
$trigger.Delay='PT5S'
$action=$definition.Actions.Create(0)
$action.Path=[string]$p.executable
$action.Arguments=[string]$p.arguments
$action.WorkingDirectory=Split-Path -Parent $p.executable
$definition.Settings.Enabled=$true
$definition.Settings.AllowDemandStart=$true
$definition.Settings.DisallowStartIfOnBatteries=$false
$definition.Settings.StopIfGoingOnBatteries=$false
$definition.Settings.StartWhenAvailable=$true
$definition.Settings.ExecutionTimeLimit='PT0S'
$definition.Settings.MultipleInstances=2 # IgnoreNew; app mutex also prevents duplicates.
$definition.Settings.RestartInterval='PT1M'
$definition.Settings.RestartCount=3
$task=$folder.RegisterTaskDefinition($name,$definition,6,$sid,$null,3,$null)
if (-not $task.Enabled -or $task.Definition.Actions.Item(1).Path -ne $p.executable) { throw 'Startup task verification failed.' }
if ($legacy) { Remove-Item -LiteralPath $p.link }
@{enabled=$true;engine='logon task';delay_seconds=5;battery_allowed=$true;administrator=$false} | ConvertTo-Json -Compress
