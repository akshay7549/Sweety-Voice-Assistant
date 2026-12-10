param([Parameter(Mandatory=$true)][string]$ConfigPath)
$ErrorActionPreference='Stop'
$config=Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($config.id -notmatch '^[a-zA-Z0-9-]{1,50}$' -or -not $config.text -or $config.text.Length -gt 200 -or $config.repeat_count -lt 1 -or $config.repeat_count -gt 10) { throw 'Invalid wake alarm configuration' }
$directory=Split-Path -Parent $ConfigPath
$statePath=Join-Path $directory ($config.id+'-last-run.json')
function Save-State($value) {
    $temporary=$statePath+'.tmp'
    [IO.File]::WriteAllText($temporary,($value|ConvertTo-Json -Depth 6),[Text.UTF8Encoding]::new($false))
    Move-Item -LiteralPath $temporary -Destination $statePath -Force
}
$gate=New-Object Threading.Mutex($false,('Local\SweetyWakeAlarm-'+$config.id))
$acquired=$false;$speaker=$null;$audio=$null;$modern=$null;$waveBytes=$null
$state=@{id=$config.id;date_local=(Get-Date -Format 'yyyy-MM-dd');started_utc=[DateTime]::UtcNow.ToString('o');status='starting';spoken_count=0;requested_count=[int]$config.repeat_count;pid=$PID}
try {
    try {$acquired=$gate.WaitOne(0)} catch [Threading.AbandonedMutexException] {$acquired=$true}
    if (-not $acquired) { exit 0 }
    if ($config.mode -eq 'daily' -and (Test-Path -LiteralPath $statePath)) {
        $previous=Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($previous.date_local -eq $state.date_local) {
            $state.spoken_count=[Math]::Min([int]$previous.spoken_count,[int]$config.repeat_count)
            if ($state.spoken_count -ge $config.repeat_count) { exit 0 }
        }
    }
    if ($config.mode -eq 'daily') {
        $due=(Get-Date).Date.Add([DateTime]::ParseExact([string]$config.time,'HH:mm',[Globalization.CultureInfo]::InvariantCulture).TimeOfDay)
        $late=((Get-Date)-$due).TotalSeconds
        $limit=600
        if($null -ne $config.maximum_late_minutes){$limit=[Math]::Min(600,[Math]::Max(0,[int]$config.maximum_late_minutes*60))}
        $state.scheduled_local=$due.ToString('o');$state.late_seconds=[Math]::Round($late)
        if($late -lt 0 -or $late -gt $limit){$state.status='skipped-outside-alarm-window';Save-State $state;exit 0}
    }
    Save-State $state
    Add-Type -AssemblyName System.Speech
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace SweetyWakeAlarm {
 [ComImport,Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerator {}
 [ComImport,Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface IDevices {
  void EnumAudioEndpoints(int flow,uint mask,out IntPtr devices);
  void GetDefaultAudioEndpoint(int flow,int role,out IDevice device);
 }
 [ComImport,Guid("D666063F-1587-4E43-81F1-B948E807363F"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface IDevice {void Activate(ref Guid iid,uint context,IntPtr parameters,[MarshalAs(UnmanagedType.IUnknown)] out object result);void OpenPropertyStore(uint mode,out IntPtr store);void GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);}
 [ComImport,Guid("5CDF2C82-841E-4546-9722-0CF74078229A"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface IEndpoint {
  void RegisterControlChangeNotify(IntPtr callback);void UnregisterControlChangeNotify(IntPtr callback);void GetChannelCount(out uint count);
  void SetMasterVolumeLevel(float value,ref Guid context);void SetMasterVolumeLevelScalar(float value,ref Guid context);
  void GetMasterVolumeLevel(out float value);void GetMasterVolumeLevelScalar(out float value);
  void SetChannelVolumeLevel(uint channel,float value,ref Guid context);void SetChannelVolumeLevelScalar(uint channel,float value,ref Guid context);
  void GetChannelVolumeLevel(uint channel,out float value);void GetChannelVolumeLevelScalar(uint channel,out float value);
  void SetMute([MarshalAs(UnmanagedType.Bool)] bool value,ref Guid context);void GetMute([MarshalAs(UnmanagedType.Bool)] out bool value);
 }
 [ComImport,Guid("BFA971F1-4D5E-40BB-935E-967039BFBEE4"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface ISessions {void GetAudioSessionControl(ref Guid session,uint flags,out IntPtr control);void GetSimpleAudioVolume(ref Guid session,uint flags,out ISimple volume);}
 [ComImport,Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
 interface ISimple {void SetMasterVolume(float value,ref Guid context);void GetMasterVolume(out float value);void SetMute([MarshalAs(UnmanagedType.Bool)] bool value,ref Guid context);void GetMute([MarshalAs(UnmanagedType.Bool)] out bool value);}
 public sealed class Audio : IDisposable {
  object enumerator,deviceObject,endpointObject,sessionObject;IEndpoint endpoint;ISimple session;
  Guid context=Guid.Empty;float before,sessionBefore,raised;bool muted,sessionMuted,changed,sessionChanged;
  public string DeviceId {get;private set;} public float Before {get{return before;}}
  [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
  public static void HoldAwake(){SetThreadExecutionState(0x80000003);}
  public static void ReleaseAwake(){SetThreadExecutionState(0x80000000);}
  public static byte[] LoudSpeech(byte[] wave,out float rms,out float gain) {
   rms=0;gain=1;int data=0,length=0;int format=0,bits=0;
   for(int offset=12;offset+8<=wave.Length;) {
    int size=BitConverter.ToInt32(wave,offset+4);if(size<0||size>wave.Length-offset-8)break;
    string tag=System.Text.Encoding.ASCII.GetString(wave,offset,4);
    if(tag=="fmt "&&size>=16){format=BitConverter.ToUInt16(wave,offset+8);bits=BitConverter.ToUInt16(wave,offset+22);}
    if(tag=="data"){data=offset+8;length=size;break;}
    offset+=8+size+(size%2);
   }
   if(format!=1||bits!=16||length<2)return wave;
   double energy=0;for(int i=data;i+1<data+length;i+=2){double sample=BitConverter.ToInt16(wave,i);energy+=sample*sample;}
   rms=(float)Math.Sqrt(energy/(length/2));if(rms<1)return wave;
   gain=(float)Math.Min(6,Math.Max(1,6500/rms));if(gain<1.05)return wave;
   byte[] louder=(byte[])wave.Clone();
   for(int i=data;i+1<data+length;i+=2){short sample=BitConverter.ToInt16(wave,i);short value=(short)(30000*Math.Tanh(sample*gain/32767.0));byte[] pair=BitConverter.GetBytes(value);louder[i]=pair[0];louder[i+1]=pair[1];}
   return louder;
  }
  public Audio(float minimum) {
   try {
   enumerator=new Enumerator();IDevice device;((IDevices)enumerator).GetDefaultAudioEndpoint(0,1,out device);deviceObject=device;
   string id;device.GetId(out id);DeviceId=id;
   Guid iid=new Guid("5CDF2C82-841E-4546-9722-0CF74078229A");device.Activate(ref iid,23,IntPtr.Zero,out endpointObject);endpoint=(IEndpoint)endpointObject;
   endpoint.GetMasterVolumeLevelScalar(out before);endpoint.GetMute(out muted);raised=Math.Max(before,minimum);
   iid=new Guid("BFA971F1-4D5E-40BB-935E-967039BFBEE4");device.Activate(ref iid,23,IntPtr.Zero,out sessionObject);
   ((ISessions)sessionObject).GetSimpleAudioVolume(ref context,0,out session);
   session.GetMasterVolume(out sessionBefore);session.GetMute(out sessionMuted);
   // Remember each change before making it, so ordinary failures restore it.
   changed=true;endpoint.SetMasterVolumeLevelScalar(raised,ref context);if(muted)endpoint.SetMute(false,ref context);
   sessionChanged=true;session.SetMasterVolume(1,ref context);if(sessionMuted)session.SetMute(false,ref context);
   } catch {Dispose();throw;}
  }
  public void Dispose() {
   try {if(sessionChanged){float current;bool mute;session.GetMasterVolume(out current);session.GetMute(out mute);if(Math.Abs(current-1)<0.001)session.SetMasterVolume(sessionBefore,ref context);if(sessionMuted&&!mute)session.SetMute(true,ref context);}}
   finally {try {if(changed){float current;bool mute;endpoint.GetMasterVolumeLevelScalar(out current);endpoint.GetMute(out mute);if(Math.Abs(current-raised)<0.001)endpoint.SetMasterVolumeLevelScalar(before,ref context);if(muted&&!mute)endpoint.SetMute(true,ref context);}}
    finally {foreach(object item in new object[]{session,sessionObject,endpointObject,deviceObject,enumerator})if(item!=null&&Marshal.IsComObject(item))Marshal.ReleaseComObject(item);}}
  }
 }
}
'@
    [SweetyWakeAlarm.Audio]::HoldAwake()
    for($attempt=0;$attempt -lt 6;$attempt++) {
        try {$audio=New-Object SweetyWakeAlarm.Audio([single]0.90);break}
        catch {if($attempt -eq 5){throw};Start-Sleep -Seconds 2}
    }
    try {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        $null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
        $null=[Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
        $modern=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
        $chosen=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object {$_.Language -eq 'en-IN' -and $_.Gender.ToString() -eq 'Female'} | Select-Object -First 1
        if(-not $chosen){throw 'Installed Indian female speech voice unavailable'}
        $modern.Voice=$chosen
        $method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'} | Select-Object -First 1
        $operation=$modern.SynthesizeTextToStreamAsync([string]$config.text)
        $pending=$method.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($operation))
        $stream=$pending.GetAwaiter().GetResult()
        try {
            $read=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
            $memory=New-Object IO.MemoryStream
            try {$read.CopyTo($memory);$waveBytes=$memory.ToArray()} finally {$memory.Dispose();$read.Dispose()}
        } finally {$stream.Dispose()}
        [single]$waveRms=0;[single]$waveGain=1
        $waveBytes=[SweetyWakeAlarm.Audio]::LoudSpeech($waveBytes,[ref]$waveRms,[ref]$waveGain)
        $state.voice_wave_rms=$waveRms;$state.voice_gain=$waveGain
        $state.voice=$modern.Voice.DisplayName;$state.culture=$modern.Voice.Language;$state.engine='Windows OneCore offline'
    } catch {
        $state.voice_fallback_reason=$_.Exception.Message
        if($modern){$modern.Dispose();$modern=$null}
        $speaker=New-Object System.Speech.Synthesis.SpeechSynthesizer
        $chosen=$speaker.GetInstalledVoices() | Where-Object {$_.Enabled -and $_.VoiceInfo.Gender -eq 'Female' -and $_.VoiceInfo.Culture.Name -eq 'en-IN'} | Select-Object -First 1
        if(-not $chosen){throw 'Indian female voice unavailable; no US voice substituted'}
        $speaker.SelectVoice($chosen.VoiceInfo.Name)
        $speaker.Volume=100;$speaker.Rate=-1;$speaker.SetOutputToDefaultAudioDevice()
        $state.voice=$speaker.Voice.Name;$state.culture=$speaker.Voice.Culture.Name;$state.engine='Windows SAPI offline'
    }
    $state.device_id=$audio.DeviceId;$state.master_before=$audio.Before
    $state.status='speaking';Save-State $state
    for($index=[int]$state.spoken_count;$index -lt [int]$config.repeat_count;$index++) {
        if($waveBytes){
            $playStream=[IO.MemoryStream]::new([byte[]]$waveBytes,$false)
            $player=[System.Media.SoundPlayer]::new($playStream)
            try {$player.PlaySync()} finally {$player.Dispose();$playStream.Dispose()}
        } else {$speaker.Speak([string]$config.text)}
        $state.spoken_count=$index+1;$state.last_phrase_utc=[DateTime]::UtcNow.ToString('o');Save-State $state
        if($index+1 -lt [int]$config.repeat_count){Start-Sleep -Seconds 2}
    }
    $state.status='completed';$state.finished_utc=[DateTime]::UtcNow.ToString('o');Save-State $state
} catch {
    $state.status='failed';$state.error=$_.Exception.Message;$state.finished_utc=[DateTime]::UtcNow.ToString('o');Save-State $state
    exit 1
} finally {
    if($speaker){$speaker.Dispose()}
    if($modern){$modern.Dispose()}
    if($audio){try{$audio.Dispose();$state.volume_restored=$true}catch{$state.volume_restored=$false;$state.restore_error=$_.Exception.Message}}
    if('SweetyWakeAlarm.Audio' -as [type]){[SweetyWakeAlarm.Audio]::ReleaseAwake()}
    if($acquired){if($state.status -in @('completed','failed')){Save-State $state};$gate.ReleaseMutex()}
    $gate.Dispose()
}
