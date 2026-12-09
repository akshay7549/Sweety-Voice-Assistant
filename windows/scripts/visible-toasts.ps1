$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$framework=[System.Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
$refs=@((Join-Path $framework 'WPF\UIAutomationClient.dll'),(Join-Path $framework 'WPF\UIAutomationTypes.dll'),(Join-Path $framework 'WPF\WindowsBase.dll'),(Join-Path $framework 'System.Core.dll'),(Join-Path $framework 'System.dll'))
Add-Type -Path (Join-Path $PSScriptRoot 'VisibleToasts.cs') -ReferencedAssemblies $refs
[Console]::WriteLine('READY');[Console]::Out.Flush()
while($true){
    $items=@([SweetyVisibleToasts.Reader]::Read())
    $json=ConvertTo-Json -InputObject $items -Depth 4 -Compress
    [Console]::WriteLine($json);[Console]::Out.Flush()
    Start-Sleep -Milliseconds 1200
}
