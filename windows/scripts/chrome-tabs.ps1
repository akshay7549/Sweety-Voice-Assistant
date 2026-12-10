$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.Encoding]::UTF8
$request=[Console]::In.ReadToEnd() | ConvertFrom-Json
$attempted=$false
try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class SweetyChromeTabWindow {
 [DllImport("user32.dll")] public static extern bool IsWindow(IntPtr hwnd);
}
'@
    $hwnd=[IntPtr]([long]$request.hwnd)
    $process=Get-Process -Id $request.pid
    $created=([DateTimeOffset]($process.StartTime.ToUniversalTime())).ToUnixTimeMilliseconds()/1000.0
    if ($process.ProcessName -ne 'chrome' -or [Math]::Abs($created-[double]$request.created) -gt 0.1) { throw 'Chrome process identity changed.' }
    $root=[Windows.Automation.AutomationElement]::FromHandle($hwnd)
    if ($null -eq $root -or $root.Current.ProcessId -ne $request.pid) { throw 'Chrome window identity changed.' }
    $condition=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::TabItem)
    function ReadTabs {
        $items=New-Object System.Collections.Generic.List[object]
        foreach ($element in $root.FindAll([Windows.Automation.TreeScope]::Descendants,$condition)) {
            try {
                if ($element.Current.ProcessId -ne $request.pid) { continue }
                $ancestor=$element;$document=$false
                for ($depth=0;$depth -lt 35;$depth++) {
                    $ancestor=[Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($ancestor)
                    if ($null -eq $ancestor -or $ancestor.Equals($root)) { break }
                    if ($ancestor.Current.ControlType -eq [Windows.Automation.ControlType]::Document) { $document=$true;break }
                }
                if ($document) { continue }
                $pattern=$null
                if (-not $element.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern,[ref]$pattern)) { continue }
                $title=$element.Current.Name -replace '\s+-\s+Memory usage\b.*$',''
                $items.Add(@{element=$element;title=$title;selected=$pattern.Current.IsSelected;pattern=$pattern;identity=($element.GetRuntimeId() -join ',')})
            } catch [Windows.Automation.ElementNotAvailableException] { continue }
        }
        return ,$items
    }
    $tabs=ReadTabs
    for ($retry=0;$tabs.Count -eq 0 -and $retry -lt 4;$retry++) { Start-Sleep -Milliseconds 250;$tabs=ReadTabs }
    if ($tabs.Count -eq 0) { throw 'Chrome tab strip accessible nahi hai. Chrome saamne kholkar dobara boliye.' }
    function TabList($items) {
        $output=@();$number=0
        foreach ($item in $items) { $number++;$output+=@{number=$number;title=$item.title;selected=$item.selected} }
        return ,$output
    }
    if ($request.operation -eq 'list') {
        @{ok=$true;tabs=(TabList $tabs);verified=$true} | ConvertTo-Json -Depth 5 -Compress
        return
    }
    $chosen=([string]$request.tab).Trim()
    if ($chosen -match '^(?i:current|active|this|current tab|active tab)$') { $chosen='' }
    if (-not $chosen) { $targets=@($tabs | Where-Object selected) }
    elseif ($chosen -match '^\d+$') {
        $number=[int]$chosen
        $targets=@(if ($number -ge 1 -and $number -le $tabs.Count) { $tabs[$number-1] })
    } else {
        $targets=@($tabs | Where-Object { $_.title -ieq $chosen })
        if ($targets.Count -eq 0 -and $chosen.Length -ge 2) { $targets=@($tabs | Where-Object { $_.title.IndexOf($chosen,[StringComparison]::OrdinalIgnoreCase) -ge 0 }) }
    }
    if ($targets.Count -ne 1) { throw 'Ek unique tab nahi mila. Tab list ka number ya unique title boliye.' }
    $target=$targets[0]
    if ($request.operation -in @('select','read')) {
        $attempted=$true;$target.pattern.Select()
        Start-Sleep -Milliseconds 150
        $after=ReadTabs
        $selected=@($after | Where-Object { $_.identity -eq $target.identity -and $_.selected })
        if ($selected.Count -ne 1) { throw 'Tab selection verify nahi hui; koi close nahi hua.' }
        if ($request.operation -eq 'read') {
            $docCondition=New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Document)
            $documents=@()
            for ($readRetry=0;$readRetry -lt 8;$readRetry++) {
                $documents=@($root.FindAll([Windows.Automation.TreeScope]::Descendants,$docCondition) | Where-Object { -not $_.Current.IsOffscreen })
                if ($documents.Count -gt 0) { break }
                Start-Sleep -Milliseconds 200
            }
            # Read the top-level page only, not unrelated browser chrome, hidden
            # tabs, password fields, or an arbitrarily selected embedded frame.
            $pages=@($documents | Where-Object {
                $parent=[Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($_)
                $nested=$false
                for ($depth=0;$depth -lt 35 -and $null -ne $parent -and -not $parent.Equals($root);$depth++) {
                    if ($parent.Current.ControlType -eq [Windows.Automation.ControlType]::Document) { $nested=$true;break }
                    $parent=[Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($parent)
                }
                -not $nested
            })
            # Chromium can retain the previously selected document with
            # IsOffscreen=False. Never read it as the newly selected tab.
            $pages=@($pages | Where-Object { $_.Current.Name -ceq $target.title })
            if ($pages.Count -ne 1) { throw 'Selected Chrome page ka unique readable document nahi mila. Page load hone dein ya screen padho boliye.' }
            $textPattern=$null
            if (-not $pages[0].TryGetCurrentPattern([Windows.Automation.TextPattern]::Pattern,[ref]$textPattern)) { throw 'Is Chrome page ka accessible text available nahi hai. Screen padho boliye.' }
            $text=$textPattern.DocumentRange.GetText(16000)
            if ([string]::IsNullOrWhiteSpace($text)) { throw 'Selected Chrome page mein readable text nahi mila.' }
            $current=ReadTabs
            if (@($current | Where-Object { $_.identity -eq $target.identity -and $_.selected -and $_.title -eq $target.title }).Count -ne 1) { throw 'Read karte waqt Chrome tab badal gaya. Result discard kiya.' }
            @{ok=$true;verified=$true;title=$target.title;text=$text;source='Chrome accessibility';truncated=($text.Length -ge 16000)} | ConvertTo-Json -Depth 5 -Compress
            return
        }
        @{ok=$true;verified=$true;title=$target.title;tabs=(TabList $after)} | ConvertTo-Json -Depth 5 -Compress
        return
    }
    if ($request.operation -ne 'close') { throw 'Unsupported Chrome tab operation.' }
    $buttons=$target.element.FindAll([Windows.Automation.TreeScope]::Descendants,(New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::ControlTypeProperty,[Windows.Automation.ControlType]::Button)))
    $close=@($buttons | Where-Object { $_.Current.IsEnabled -and $_.Current.Name -match '^(?i:Close|Close tab|Close .+|\u092c\u0902\u0926\s+\u0915\u0930\u0947\u0902|\u091f\u0948\u092c\s+\u092c\u0902\u0926\s+\u0915\u0930\u0947\u0902)$' })
    if ($close.Count -ne 1) { throw 'Is tab ka unique Close control nahi mila. Blind shortcut ya app-close nahi kiya.' }
    $pattern=$null
    if ($close[0].TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) {
        $attempted=$true;$pattern.Invoke()
    } elseif ($close[0].TryGetCurrentPattern([Windows.Automation.LegacyIAccessiblePattern]::Pattern,[ref]$pattern)) {
        $attempted=$true;$pattern.DoDefaultAction()
    } else { throw 'Chrome Close control invocation unavailable.' }
    $deadline=[DateTime]::UtcNow.AddSeconds(3);$verified=$false;$windowClosed=$false;$remaining=$tabs.Count
    do {
        Start-Sleep -Milliseconds 150
        $windowClosed=-not [SweetyChromeTabWindow]::IsWindow($hwnd)
        if ($windowClosed) { $remaining=0;$verified=$tabs.Count -eq 1;break }
        try {
            $after=ReadTabs;$remaining=$after.Count
            $targetRemaining=@($after | Where-Object { $_.identity -eq $target.identity }).Count
            if ($remaining -eq $tabs.Count-1 -and $remaining -gt 0 -and $targetRemaining -eq 0) { $verified=$true;break }
        } catch [Windows.Automation.ElementNotAvailableException] { }
    } while ([DateTime]::UtcNow -lt $deadline)
    if (-not $verified) { throw 'Close request bheja, lekin tab hatna verify nahi hua. Unsaved dialog ho sakta hai; doosra close nahi bheja.' }
    @{ok=$true;tab_closed=$true;verified=$true;title=$target.title;remaining_tabs=$remaining;window_closed=$windowClosed} | ConvertTo-Json -Depth 4 -Compress
} catch {
    @{ok=$false;attempted=$attempted;error=$_.Exception.Message} | ConvertTo-Json -Compress
}
