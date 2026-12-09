$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$payload = [Console]::In.ReadToEnd() | ConvertFrom-Json
try {
    $framework = [System.Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()
    $refs = @(
        (Join-Path $framework 'WPF\UIAutomationClient.dll'),
        (Join-Path $framework 'WPF\UIAutomationTypes.dll'),
        (Join-Path $framework 'WPF\WindowsBase.dll'),
        (Join-Path $framework 'System.dll'),
        (Join-Path $framework 'System.Core.dll')
    )
    Add-Type -Path (Join-Path $PSScriptRoot 'WhatsAppAutomation.cs') -ReferencedAssemblies $refs
    [MaxWhatsApp.Automation]::Run([string]$payload.mode, [string]$payload.label,
        [string]$payload.phone, [string]$payload.text, [long]$payload.handle) | ConvertTo-Json -Compress -Depth 4
} catch {
    @{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress
}
