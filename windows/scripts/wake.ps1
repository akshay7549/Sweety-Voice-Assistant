$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$installed = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
$info = $installed | Select-Object -First 1
if ($payload.language) {
    $info = $installed | Where-Object { $_.Culture.Name -eq $payload.language } | Select-Object -First 1
}
if (-not $info) { throw 'No matching Windows speech recognizer. Choose an installed language, such as en-US.' }
$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine($info)
try {
    $builder = New-Object System.Speech.Recognition.GrammarBuilder
    $builder.Culture = $info.Culture
    $choices = New-Object System.Speech.Recognition.Choices
    if ($payload.stop_only) {
        $choices.Add('sweetie stop')
        $choices.Add('sweety stop')
        $choices.Add('ruk jao')
        $choices.Add('ruk jaao')
        $choices.Add('rook jao')
    } else {
    # Only the explicitly requested wake phrase may leave the paused state.
    $choices.Add('hey sweetie')
    }
    $builder.Append($choices)
    $grammar = New-Object System.Speech.Recognition.Grammar($builder)
    $grammar.Name = 'maxWake'
    $engine.LoadGrammar($grammar)
    if ($payload.audio_file) { $engine.SetInputToWaveFile([string]$payload.audio_file) }
    else { $engine.SetInputToDefaultAudioDevice() }
    [Console]::WriteLine('READY')
    [Console]::Out.Flush()
    while ($true) {
        $result = $engine.Recognize([TimeSpan]::FromSeconds(3))
        if ($result) {
            $heard = ($result.Text.ToLowerInvariant() -replace '[^a-z ]', '').Trim()
            $sweetyPhrase = $heard -in @('hey sweety', 'hey sweetie')
            $stopPhrase = $payload.stop_only -and $heard -in @('sweetie stop','sweety stop','ruk jao','ruk jaao','rook jao')
            if (($stopPhrase -and $result.Confidence -ge 0.75) -or (-not $payload.stop_only -and $sweetyPhrase -and $result.Confidence -ge 0.65)) {
                [Console]::WriteLine('WAKE')
                [Console]::Out.Flush()
                break
            }
        }
        # Test files contain one utterance; a finished WAV detaches its audio input.
        if ($payload.audio_file) { break }
    }
} finally { $engine.Dispose() }
