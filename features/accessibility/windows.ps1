$accessibilityChecks = Join-Path $PSScriptRoot checks.py
$nativeUiaSource = Join-Path $PSScriptRoot NativeUiaProperties.cs
$controlWalker = [System.Windows.Automation.TreeWalker]::ControlViewWalker

function Invoke-AccessibilityCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $accessibilityChecks @args 2>&1
    foreach ($line in $output) { Driver-Log "$line" }
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
}

function Read-ControlView($Element, $Parent, $Rows, [string]$Phase) {
    $current = $Element.Current
    $id = $Rows.Count
    $role = $current.ControlType.ProgrammaticName -replace '^ControlType\.', ''
    $runtimeId = [int[]]$Element.GetRuntimeId()
    $controlTypeId = [int]$current.ControlType.Id
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $row = [ordered]@{
        id = $id
        native_id = ($runtimeId -join ',')
        parent = $Parent
        role = $role
        name = $current.Name
        selected = if ($selected) { $selected.Current.IsSelected } else { $null }
        focused = $current.HasKeyboardFocus
    }
    if ($Phase -like 'palette-*' -and $role -in @('List', 'ListItem')) {
        $bounds = $current.BoundingRectangle
        $row['bounds'] = if ($bounds.IsEmpty) { @(0, 0, 0, 0) } else {
            @($bounds.X, $bounds.Y, $bounds.Width, $bounds.Height)
        }
        if ($role -eq 'ListItem') {
            $values = [NativeUiaProperties]::ReadForElement($script:yardHandle, $current.Name,
                $runtimeId, $controlTypeId,
                [NativeUiaProperties]::PositionInSet, [NativeUiaProperties]::SizeOfSet)
            $row['position'] = $values[0]
            $row['size'] = $values[1]
        }
    }
    if ($Phase -eq 'tree' -and $role -eq 'TabItem' -and $current.Name -cin @('Overview', 'Details')) {
        $values = [NativeUiaProperties]::ReadForElement($script:yardHandle, $current.Name,
            $runtimeId, $controlTypeId,
            [NativeUiaProperties]::PositionInSet, [NativeUiaProperties]::SizeOfSet)
        $row['position'] = $values[0]
        $row['size'] = $values[1]
    }
    if (($Phase -eq 'about' -and $current.Name -ceq 'About') -or
        ($Phase -eq 'palette' -and $current.Name -ceq 'Command palette') -or
        ($Phase -eq 'error-toast' -and $current.Name -ceq 'Error from the tour')) {
        $values = [NativeUiaProperties]::ReadForElement($script:yardHandle, $current.Name,
            $runtimeId, $controlTypeId,
            [NativeUiaProperties]::AriaRole, [NativeUiaProperties]::LiveSetting)
        $row['aria'] = $values[0]
        $row['live'] = $values[1]
    }
    $Rows.Add($row)
    for ($child = $controlWalker.GetFirstChild($Element); $child; $child = $controlWalker.GetNextSibling($child)) {
        Read-ControlView $child $id $Rows $Phase
    }
}

function Observe-AccessibilityTree([string]$Phase, [string]$Name, [switch]$Absent) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $rows = @()
    do {
        try {
            $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $next = [System.Collections.Generic.List[object]]::new()
            Read-ControlView $window $null $next $Phase
            $rows = $next.ToArray()
            if (($rows.name -ccontains $Name) -ne $Absent.IsPresent) { break }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # A frame can replace a provider while we are walking it.
        }
        Start-Sleep -Milliseconds 150
    } while ($clock.Elapsed.TotalSeconds -lt 5)
    $file = Join-Path $caseDir "$Phase-uia.json"
    ConvertTo-Json -InputObject @($rows) -Depth 4 | Set-Content -LiteralPath $file -Encoding UTF8
    if ($rows.Count -eq 0) { throw "UIA returned no ControlView snapshot for '$Phase'." }
    Invoke-AccessibilityCheck windows $Phase $file
}

function Invoke-AccessibilityButton([string]$Label) {
    $button = Wait-Observation "UIA Button '$Label'" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        Find-YardButton $window $Label
    } 5
    Invoke-Element $button
    Driver-Log "Activated UIA Button '$Label'."
}

function Send-AccessibilityKey([string]$Key) {
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait($Key)
}

function Save-PaletteScrollTree([string]$Phase) {
    $ErrorActionPreference = 'Stop'
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    $rows = [System.Collections.Generic.List[object]]::new()
    Read-ControlView $window $null $rows "palette-$Phase"
    $file = Join-Path $caseDir "palette-$Phase-uia.json"
    ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 5 | Set-Content -LiteralPath $file -Encoding UTF8
    return $file
}

function Test-PaletteScroll {
    $ErrorActionPreference = 'Continue' # Polling checks may reject a transitional native tree.
    Send-AccessibilityKey '^+p'
    Send-AccessibilityKey '^a{BACKSPACE}'
    # Save every attempt, including a failing final native tree, as report evidence.
    $baseline = $null
    $plan = $null
    $clock = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            $baseline = Save-PaletteScrollTree initial
            $output = & python $accessibilityChecks palette-plan windows $baseline 2>&1
            if ($LASTEXITCODE -eq 0) { $plan = ($output -join "`n") | ConvertFrom-Json; break }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            $output = @('UIA replaced a provider while capturing the palette.')
        }
        Start-Sleep -Milliseconds 150
    } while ($clock.Elapsed.TotalSeconds -lt 5)
    if (-not $plan) { throw ($output -join ' ') }
    Driver-Log "OS observation [palette-initial] $($plan.down) initially drawn; Down x$($plan.down) selects an offscreen result."
    for ($index = 0; $index -lt $plan.down; $index++) { Send-AccessibilityKey '{DOWN}' }
    foreach ($phase in @('scrolled', 'filtered', 'cleared')) {
        if ($phase -eq 'filtered') { Send-AccessibilityKey $plan.filter }
        if ($phase -eq 'cleared') { Send-AccessibilityKey '^a{BACKSPACE}' }
        $clock.Restart()
        do {
            $passed = $false
            try {
                $file = Save-PaletteScrollTree $phase
                $output = & python $accessibilityChecks palette-scroll windows $phase $file $baseline 2>&1
                $passed = $LASTEXITCODE -eq 0
            } catch [System.Windows.Automation.ElementNotAvailableException] {
                $output = @('UIA replaced a provider while capturing the palette.')
            }
            if ($passed) { break }
            Start-Sleep -Milliseconds 150
        } while ($clock.Elapsed.TotalSeconds -lt 5)
        foreach ($line in $output) { Driver-Log "$line" }
        if (-not $passed) { throw ($output -join ' ') }
    }
}

function Test-DialogsAndAlerts {
    $failures = [System.Collections.Generic.List[string]]::new()
    foreach ($stage in @(
        { Invoke-AccessibilityButton 'Open About'; Observe-AccessibilityTree about About },
        { Send-AccessibilityKey '{ESC}'; Observe-AccessibilityTree about-closed About -Absent },
        { Invoke-AccessibilityButton 'Show error toast'; Observe-AccessibilityTree error-toast 'Error from the tour' },
        { Invoke-AccessibilityButton 'Dismiss'; Observe-AccessibilityTree error-toast-closed 'Error from the tour' -Absent },
        { Invoke-AccessibilityButton 'Show info toast'
          Observe-AccessibilityTree info-toast 'Information from the tour' }
    )) {
        try { & $stage }
        catch { $failures.Add($_.Exception.Message) }
    }
    if ($failures.Count) { throw ($failures -join ' ') }
}

function Test-AccessibilityValue {
    $field = Wait-Observation "UIA control 'Name'" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        Find-Element $window @{ Name = 'Name' }
    } 5
    $role = $field.Current.ControlType.ProgrammaticName
    Driver-Log "OS observation [set-value] $role 'Name'."
    if ($role -cnotin @('ControlType.Edit', 'ControlType.Text')) {
        throw 'UIA Name is not an Edit or Text control.'
    }
    $pattern = Get-Pattern $field ([System.Windows.Automation.ValuePattern]::Pattern)
    if (-not $pattern) { throw 'UIA Name exposes no ValuePattern.' }
    $sample = & python $accessibilityChecks sample
    if ($LASTEXITCODE -ne 0) { throw 'Could not load the set-value fixture.' }
    $pattern.SetValue($sample)
    [void](Wait-Observation 'UIA ValuePattern readback of the fixture' {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $fresh = Find-Element $window @{ Name = 'Name' }
        if ($fresh) {
            $value = Get-Pattern $fresh ([System.Windows.Automation.ValuePattern]::Pattern)
            if ($value) { $value.Current.Value -ceq $sample }
        }
    } 5)
    Driver-Log 'OS observation [set-value] ValuePattern write and readback matched the fixture.'
    Trace text-input-set-value --field "length=$($sample.Length)" --message set
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Start-Yard $feature.tour '1'
        if ($Name -in @('tree', 'dialog-and-alerts', 'palette', 'palette-scroll') -and -not ('NativeUiaProperties' -as [type])) {
            Add-Type -Path $nativeUiaSource
        }
        switch ($Name) {
            'tree' { Observe-AccessibilityTree tree 'Dump tree' }
            'dialog-and-alerts' { Test-DialogsAndAlerts }
            'set-value' { Test-AccessibilityValue }
            'palette' {
                Send-AccessibilityKey '^+p'
                Observe-AccessibilityTree palette Command
            }
            'palette-scroll' { Test-PaletteScroll }
            'dump-and-errors' {
                Invoke-AccessibilityButton 'Dump tree'
                Driver-Log "OS observation [before-dump] UIA Button 'Dump tree'."
                Trace a11y-tour-dump --message 'wrote tree'
                Invoke-AccessibilityCheck dump (Join-Path $env:YARD_HOME 'logs/a11y-tree.json')
            }
        }
    })
}
