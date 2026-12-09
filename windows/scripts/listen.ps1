$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if ($installed.Count -eq 0) { throw 'No Windows speech recognizer installed. Install a speech language in Windows Settings, or type commands.' }
$info = $installed | Select-Object -First 1
if ($payload.language) {
    $info = $installed | Where-Object { $_.Culture.Name -eq $payload.language } | Select-Object -First 1
    if (-not $info) { throw 'Requested recognition language is not installed.' }
}
$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
try {
    $engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
    $engine.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(900)
    $engine.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromMilliseconds(1400)
    $engine.BabbleTimeout = [TimeSpan]::FromSeconds(8)
    if ($payload.audio_file) { $engine.SetInputToWaveFile([string]$payload.audio_file) }
    else { $engine.SetInputToDefaultAudioDevice() }
    if ($payload.beep -and -not $payload.audio_file) { [System.Media.SystemSounds]::Asterisk.Play() }
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $result = $null
    # Recognize can return null after rejected noise (including the ready beep).
    # Keep the same microphone open and wait for the owner's actual command.
    do {
        $remaining = 20 - $timer.Elapsed.TotalSeconds
        if ($remaining -le 0) { break }
        $result = $engine.Recognize([TimeSpan]::FromSeconds($remaining))
        if ($result -or $payload.audio_file) { break }
    } while ($timer.Elapsed.TotalSeconds -lt 20)
    if ($result) {
        [Console]::Write((@{status='recognized'; text=$result.Text} | ConvertTo-Json -Compress))
    } else {
        [Console]::Write((@{status='no_speech'} | ConvertTo-Json -Compress))
    }
} finally { $engine.Dispose() }
