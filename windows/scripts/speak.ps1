$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if($payload.prefer_female){
        $female=$voice.GetInstalledVoices() | Where-Object {$_.Enabled -and $_.VoiceInfo.Gender -eq 'Female'} | Sort-Object @{Expression={if($_.VoiceInfo.Culture.Name -eq 'hi-IN'){0}elseif($_.VoiceInfo.Culture.Name -eq 'en-IN'){1}else{2}}} | Select-Object -First 1
        if($female){$voice.SelectVoice($female.VoiceInfo.Name)}
    }
    $voice.SetOutputToDefaultAudioDevice()
    $voice.Speak([string]$payload.text)
} finally { $voice.Dispose() }
