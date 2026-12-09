$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$p=[Console]::In.ReadToEnd() | ConvertFrom-Json
if ($p.action -notin @('pause','play')) { throw 'Choose pause or play' }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime]
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($operation,[Type]$type) {
    $task=$method.MakeGenericMethod($type).Invoke($null,@($operation))
    if (-not $task.Wait(5000)) { throw 'Media session timed out' }
    $task.GetAwaiter().GetResult()
}
$manager=Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$session=$manager.GetCurrentSession()
if (-not $session) { throw 'No active Windows media session. Player mein media session support chahiye.' }
if ($p.expected_title) {
    $properties=Await ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
    if ($properties.Title -ne $p.expected_title) { throw 'Test media session is not current; leaving user playback unchanged.' }
}
$before=$session.GetPlaybackInfo().PlaybackStatus.ToString()
$target=if ($p.action -eq 'pause') { 'Paused' } else { 'Playing' }
if ($before -ne $target -and -not ($p.action -eq 'pause' -and $before -eq 'Stopped')) {
    $accepted=if ($p.action -eq 'pause') { Await ($session.TryPauseAsync()) ([bool]) } else { Await ($session.TryPlayAsync()) ([bool]) }
    if (-not $accepted) { throw 'Player ne playback command accept nahi ki.' }
}
$deadline=[DateTime]::UtcNow.AddSeconds(3)
do {
    $after=$session.GetPlaybackInfo().PlaybackStatus.ToString()
    $verified=$after -eq $target -or ($p.action -eq 'pause' -and $after -eq 'Stopped')
    if ($verified) { break }
    Start-Sleep -Milliseconds 100
} while ([DateTime]::UtcNow -lt $deadline)
@{action=$p.action;before=$before;after=$after;verified=$verified;player=$session.SourceAppUserModelId} | ConvertTo-Json -Compress
