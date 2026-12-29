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
    if (-not $payload.stop_only) {
        $negative = New-Object System.Speech.Recognition.GrammarBuilder
        $negative.Culture = $info.Culture
        $other = New-Object System.Speech.Recognition.Choices
        foreach ($phrase in @('hello sweetie','hi sweetie','sweetie','hey','hello','ready','okay','hey google','hey siri','open whatsapp','open chrome','thank you','good morning')) { $other.Add($phrase) }
        $negative.Append($other)
        $contrast = New-Object System.Speech.Recognition.Grammar($negative)
        $contrast.Name = 'notWake'
        $engine.LoadGrammar($contrast)
    }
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
            $wordScores = @($result.Words | ForEach-Object { [double]$_.Confidence })
            $wordMinimum = ($wordScores | Measure-Object -Minimum).Minimum
            if (-not $payload.stop_only) {
                $check = @{expected=$sweetyPhrase;confidence=[double]$result.Confidence;words=$wordScores;grammar=$result.Grammar.Name}
                [Console]::WriteLine('WAKE_CHECK ' + ($check | ConvertTo-Json -Compress))
                [Console]::Out.Flush()
            }
            $wakePhrase = (-not $payload.stop_only -and $sweetyPhrase -and $result.Confidence -ge 0.85 -and $wordScores.Count -eq 2 -and $wordMinimum -ge 0.70)
            if (($stopPhrase -and $result.Confidence -ge 0.75) -or $wakePhrase) {
                if (-not $payload.stop_only) {
                    if (-not $payload.candidate_file -or -not $result.Audio) { continue }
                    $duration = $result.Audio.Duration.TotalSeconds
                    if ($duration -lt 0.25 -or $duration -gt 4) { continue }
                    $stream = [System.IO.File]::Create([string]$payload.candidate_file)
                    try { $result.Audio.WriteToWaveStream($stream) }
                    finally { $stream.Dispose() }
                    $evidence = @{phrase=$heard;confidence=[double]$result.Confidence;word_confidences=$wordScores;duration=$duration}
                    [Console]::WriteLine('WAKE_EVIDENCE ' + ($evidence | ConvertTo-Json -Compress))
                }
                [Console]::WriteLine('WAKE_CONFIDENCE ' + $result.Confidence.ToString('R', [Globalization.CultureInfo]::InvariantCulture))
                [Console]::WriteLine('WAKE')
                [Console]::Out.Flush()
                break
            }
        }
        # Test files contain one utterance; a finished WAV detaches its audio input.
        if ($payload.audio_file) { break }
    }
} finally { $engine.Dispose() }
