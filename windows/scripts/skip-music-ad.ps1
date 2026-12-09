$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$chromeIds=@(Get-Process -Name chrome -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
if (-not $chromeIds.Count) { throw 'Chrome mein koi available Skip ad button nahi mila.' }
$desktop=[Windows.Automation.AutomationElement]::RootElement
$buttons=New-Object System.Collections.Generic.List[Windows.Automation.AutomationElement]
$condition=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)
for ($attempt=0; $attempt -lt 4; $attempt++) {
$windows=$desktop.FindAll([Windows.Automation.TreeScope]::Children,[Windows.Automation.Condition]::TrueCondition)
$buttons.Clear()
foreach ($window in $windows) {
    try {
        if ($window.Current.ProcessId -notin $chromeIds -or $window.Current.IsOffscreen) { continue }
        $youtube=$window.Current.Name -match 'YouTube'
        foreach ($button in $window.FindAll([Windows.Automation.TreeScope]::Descendants,$condition)) {
            $name=$button.Current.Name
            $known=$name -match '^(?i:Skip ads?|Skip advertisement|(?:विज्ञापन|ऐड|एड)\s*(?:छोड़ें|स्किप करें))$' -or ($youtube -and $name -eq 'Skip')
            if ($known -and $button.Current.IsEnabled -and -not $button.Current.IsOffscreen) { $buttons.Add($button) }
        }
    } catch [Windows.Automation.ElementNotAvailableException] { continue }
}
if ($buttons.Count -gt 0) { break }
# Chrome can enable accessibility asynchronously when the first UIA reader attaches.
Start-Sleep -Milliseconds 400
}
if ($buttons.Count -ne 1) { throw 'Ek available Skip ad button nahi mila. Unskippable ad ko skip nahi kar sakti; sahi Chrome tab saamne rakhein.' }
$button=$buttons[0]
$pattern=$null
if (-not $button.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) { throw 'Skip button ka accessible click unavailable hai.' }
$pattern.Invoke()
$verified=$false
$deadline=[DateTime]::UtcNow.AddSeconds(3)
do {
    try { $verified=$button.Current.IsOffscreen -or -not $button.Current.IsEnabled }
    catch [Windows.Automation.ElementNotAvailableException] { $verified=$true }
    if ($verified) { break }
    Start-Sleep -Milliseconds 100
} while ([DateTime]::UtcNow -lt $deadline)
@{clicked='Skip ad';verified=$verified;browser='Chrome'} | ConvertTo-Json -Compress
