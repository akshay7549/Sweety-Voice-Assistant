$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$target = [string]$request.path
$navigationTarget = if ($target -eq '::{20D04FE0-3AEA-1069-A2D8-08002B30309D}') { 'shell:MyComputerFolder' } else { $target }
$shell = New-Object -ComObject Shell.Application
function Explorer-Windows {
    @($shell.Windows() | Where-Object { try { [IO.Path]::GetFileName($_.FullName) -ieq 'explorer.exe' } catch { $false } })
}
function At-Target($window) {
    try { ([string]$window.Document.Folder.Self.Path).TrimEnd('\') -ieq $target.TrimEnd('\') } catch { $false }
}
$existing = @(Explorer-Windows)
$matches = @($existing | Where-Object { At-Target $_ })
$reused = $matches.Count -gt 0
if (-not $reused) {
    # Reuse one existing Explorer window; do not create duplicate windows on retries.
    if ($existing.Count -gt 0) {
        $existing[0].Navigate2($navigationTarget)
        $reused = $true
    } else {
        $shell.Explore($navigationTarget)
    }
}
$deadline = [DateTime]::UtcNow.AddSeconds(12)
do {
    $matches = @(Explorer-Windows | Where-Object { At-Target $_ })
    if ($matches.Count -gt 0) {
        @{ path=$target; hwnd=[long]$matches[0].HWND; verified=$true; reused=$reused } | ConvertTo-Json -Compress
        exit 0
    }
    Start-Sleep -Milliseconds 150
} while ([DateTime]::UtcNow -lt $deadline)
throw 'Explorer ne requested folder display nahi kiya. Koi success claim nahi hua.'
