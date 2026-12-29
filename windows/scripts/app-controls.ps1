$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr][long]$request.hwnd)
if ($null -eq $root -or $root.Current.ProcessId -ne $request.pid) { throw 'App window identity changed.' }
$scope = [System.Windows.Automation.TreeScope]::Descendants
$all = $root.FindAll($scope, [System.Windows.Automation.Condition]::TrueCondition)
$invoke = [System.Windows.Automation.InvokePattern]::Pattern
$value = [System.Windows.Automation.ValuePattern]::Pattern
$toggle = [System.Windows.Automation.TogglePattern]::Pattern
$expand = [System.Windows.Automation.ExpandCollapsePattern]::Pattern
$select = [System.Windows.Automation.SelectionItemPattern]::Pattern
$items = @()
$matchingControls = @()
$calculatorProcesses = @{}
$calculatorLabels = 'Zero','One','Two','Three','Four','Five','Six','Seven','Eight','Nine','Plus','Minus','Multiply by','Divide by','Equals','Decimal separator','Clear','Clear entry','Backspace'
foreach ($element in $all) {
    try {
        $current = $element.Current
        if ($current.IsOffscreen -or -not $current.IsControlElement -or -not $current.IsEnabled -or $current.IsPassword) { continue }
        $role = $current.ControlType.ProgrammaticName.Replace('ControlType.', '')
        $name = $current.Name
        if ($request.calculator) {
            $processId = $current.ProcessId
            if (-not $calculatorProcesses.ContainsKey($processId)) {
                $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
                $calculatorProcesses[$processId] = $process.Path -match '^[A-Z]:\\Program Files\\WindowsApps\\Microsoft\.WindowsCalculator_[^\\]+\\CalculatorApp\.exe$'
            }
            if (-not $calculatorProcesses[$processId]) { continue }
            $arithmeticButton = $role -eq 'Button' -and $name -in $calculatorLabels
            $numericDisplay = $role -eq 'Text' -and $name -match '^Display is [-+0-9,.Ee ]+$'
            if (-not $arithmeticButton -and -not $numericDisplay) { continue }
            if ($request.mode -ne 'inspect' -and ($request.mode -ne 'activate' -or -not $arithmeticButton)) { continue }
        }
        $id = $element.GetRuntimeId() -join '.'
        $pattern = $null
        $canInvoke = $element.TryGetCurrentPattern($invoke, [ref]$pattern)
        $canToggle = $element.TryGetCurrentPattern($toggle, [ref]$pattern)
        $canExpand = $element.TryGetCurrentPattern($expand, [ref]$pattern)
        $canSelect = $element.TryGetCurrentPattern($select, [ref]$pattern)
        $canSet = $false
        if (($role -eq 'Edit' -or $role -eq 'Document') -and $element.TryGetCurrentPattern($value, [ref]$pattern)) {
            $canSet = -not $pattern.Current.IsReadOnly
        }
        if ($request.mode -eq 'inspect') {
            if (-not $name -and -not $canSet) { continue }
            $items += @{id=$id; name=$name; role=$role; activate=($canInvoke -or $canToggle -or $canExpand -or $canSelect); edit=$canSet}
            if ($items.Count -ge 100) { break }
        } elseif ($id -eq $request.id) {
            if ($name -cne $request.name -or $role -cne $request.role) { throw 'Control changed since observation.' }
            $matchingControls += $element
        }
    } catch [System.Windows.Automation.ElementNotAvailableException] { continue }
}
if ($request.mode -eq 'inspect') {
    @{ controls = @($items) } | ConvertTo-Json -Compress -Depth 4
    exit
}
if ($matchingControls.Count -ne 1) { throw 'Control is no longer uniquely visible.' }
$element = $matchingControls[0]
$pattern = $null
if ($request.mode -eq 'set') {
    $role = $element.Current.ControlType.ProgrammaticName
    if (($role -ne 'ControlType.Edit' -and $role -ne 'ControlType.Document') -or
        -not $element.TryGetCurrentPattern($value, [ref]$pattern) -or $pattern.Current.IsReadOnly) { throw 'Control is not editable.' }
    $pattern.SetValue([string]$request.text)
    @{ verified = ($pattern.Current.Value -ceq $request.text) } | ConvertTo-Json -Compress
} elseif ($request.mode -eq 'activate') {
    if ($element.TryGetCurrentPattern($invoke, [ref]$pattern)) { $pattern.Invoke() }
    elseif ($element.TryGetCurrentPattern($expand, [ref]$pattern)) {
        if ($pattern.Current.ExpandCollapseState -eq 'Expanded') { $pattern.Collapse() }
        else { $pattern.Expand() }
    } elseif ($element.TryGetCurrentPattern($toggle, [ref]$pattern)) { $pattern.Toggle() }
    elseif ($element.TryGetCurrentPattern($select, [ref]$pattern)) { $pattern.Select() }
    else { throw 'Control does not support activation.' }
    @{ sent = $true } | ConvertTo-Json -Compress
} else { throw 'Unsupported app control operation.' }
