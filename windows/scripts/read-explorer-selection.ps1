$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$shell = New-Object -ComObject Shell.Application
$windows = @($shell.Windows() | Where-Object { try { [long]$_.HWND -eq [long]$request.hwnd -and [IO.Path]::GetFileName($_.FullName) -ieq 'explorer.exe' } catch { $false } })
if ($windows.Count -ne 1) { throw 'Exact active Explorer tab verify nahi hua. Ek folder tab saamne lao.' }
if ($request.folder_only) {
    @{path=[string]$windows[0].Document.Folder.Self.Path; folder=$true; hwnd=[long]$windows[0].HWND} | ConvertTo-Json -Compress
    exit 0
}
$items = @($windows[0].Document.SelectedItems())
if ($items.Count -ne 1) { throw 'Explorer mein ek exact file ya folder select karo, phir is file ko kholo bolo.' }
@{path=[string]$items[0].Path; folder=[bool]$items[0].IsFolder; hwnd=[long]$windows[0].HWND} | ConvertTo-Json -Compress
