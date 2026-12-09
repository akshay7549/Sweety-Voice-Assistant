param([Parameter(Mandatory=$true)][string]$TaskName,[Parameter(Mandatory=$true)][string]$ReportPath,[ValidateRange(5,120)][int]$DelaySeconds=12)
$ErrorActionPreference='Stop'
Start-Sleep -Seconds $DelaySeconds
$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
if($TaskName -ne ('Sweety Wake Alarm Test '+$sid)){throw 'Only the owned one-shot alarm test may suspend this PC'}
$service=New-Object -ComObject Schedule.Service;$service.Connect()
$task=$service.GetFolder('\').GetTask($TaskName)
if(-not $task.Enabled -or -not $task.Definition.Settings.WakeToRun -or $task.Definition.Settings.DisallowStartIfOnBatteries){throw 'Verified battery-capable wake task required before sleep'}
$remaining=($task.NextRunTime-(Get-Date)).TotalSeconds
if($remaining -lt 15 -or $remaining -gt 600){throw 'Wake task must be between 15 seconds and 10 minutes in the future'}
$state=@{task=$TaskName;wake_due_local=$task.NextRunTime.ToString('o');wake_to_run=$true;phase='armed';started_utc=[DateTime]::UtcNow.ToString('o')}
function Save-Probe{[IO.File]::WriteAllText($ReportPath,($state|ConvertTo-Json -Depth 5),[Text.UTF8Encoding]::new($false))}
Save-Probe
try {
 Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class SweetySleepProbe {
 [StructLayout(LayoutKind.Sequential)] struct Luid {public uint Low;public int High;}
 [StructLayout(LayoutKind.Sequential)] struct Privileges {public uint Count;public Luid Id;public uint Attributes;}
 [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();
 [DllImport("kernel32.dll")] static extern bool CloseHandle(IntPtr handle);
 [DllImport("advapi32.dll",SetLastError=true)] static extern bool OpenProcessToken(IntPtr process,uint access,out IntPtr token);
 [DllImport("advapi32.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool LookupPrivilegeValue(string system,string name,out Luid id);
 [DllImport("advapi32.dll",SetLastError=true)] static extern bool AdjustTokenPrivileges(IntPtr token,bool disableAll,ref Privileges desired,uint size,out Privileges previous,out uint needed);
 [DllImport("powrprof.dll",SetLastError=true)] [return:MarshalAs(UnmanagedType.U1)] static extern bool SetSuspendState([MarshalAs(UnmanagedType.U1)] bool hibernate,[MarshalAs(UnmanagedType.U1)] bool force,[MarshalAs(UnmanagedType.U1)] bool disableWake);
 public static bool Sleep() {
  IntPtr token;if(!OpenProcessToken(GetCurrentProcess(),0x28,out token))throw new Win32Exception(Marshal.GetLastWin32Error());
  Privileges previous=new Privileges();bool adjusted=false;
  try {
   Luid id;if(!LookupPrivilegeValue(null,"SeShutdownPrivilege",out id))throw new Win32Exception(Marshal.GetLastWin32Error());
   Privileges desired=new Privileges{Count=1,Id=id,Attributes=2};uint needed;
   if(!AdjustTokenPrivileges(token,false,ref desired,(uint)Marshal.SizeOf(typeof(Privileges)),out previous,out needed))throw new Win32Exception(Marshal.GetLastWin32Error());
   int error=Marshal.GetLastWin32Error();if(error==1300)throw new Win32Exception(error);adjusted=true;
   bool result=SetSuspendState(false,false,false);if(!result)throw new Win32Exception(Marshal.GetLastWin32Error());return result;
  } finally {if(adjusted){Privileges ignored;uint count;AdjustTokenPrivileges(token,false,ref previous,(uint)Marshal.SizeOf(typeof(Privileges)),out ignored,out count);}CloseHandle(token);}
 }
}
'@
 $state.phase='sleep-requested';$state.sleep_requested_utc=[DateTime]::UtcNow.ToString('o');Save-Probe
 $state.api_success=[SweetySleepProbe]::Sleep()
 $state.phase='sleep-api-returned';$state.returned_utc=[DateTime]::UtcNow.ToString('o');Save-Probe
} catch {$state.phase='failed';$state.error=$_.Exception.Message;$state.returned_utc=[DateTime]::UtcNow.ToString('o');Save-Probe;exit 1}
