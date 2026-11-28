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
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $row = [ordered]@{
        id = $id
        parent = $Parent
        role = $role
        name = $current.Name
        selected = if ($selected) { $selected.Current.IsSelected } else { $null }
        focused = $current.HasKeyboardFocus
    }
    if ($Phase -eq 'tree' -and $role -eq 'TabItem' -and $current.Name -cin @('Overview', 'Details')) {
        $values = [NativeUiaProperties]::Read($script:yardHandle, $current.Name,
            [NativeUiaProperties]::PositionInSet, [NativeUiaProperties]::SizeOfSet)
        $row['position'] = $values[0]
        $row['size'] = $values[1]
    }
    if (($Phase -eq 'about' -and $current.Name -ceq 'About') -or
        ($Phase -eq 'palette' -and $current.Name -ceq 'Command palette') -or
        ($Phase -eq 'error-toast' -and $current.Name -ceq 'Error from the tour')) {
        $values = [NativeUiaProperties]::Read($script:yardHandle, $current.Name,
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

function Test-DialogsAndAlerts {
    $failures = [System.Collections.Generic.List[string]]::new()
    foreach ($stage in @(
        { Invoke-AccessibilityButton 'Open About'; Observe-AccessibilityTree about About },
        { Send-AccessibilityKey '{ESC}'; Observe-AccessibilityTree about-closed About -Absent },
        { Invoke-AccessibilityButton 'Show error toast'; Observe-AccessibilityTree error-toast 'Error from the tour' },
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
        if ($Name -in @('tree', 'dialog-and-alerts', 'palette') -and -not ('NativeUiaProperties' -as [type])) {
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
            'dump-and-errors' {
                Invoke-AccessibilityButton 'Dump tree'
                Driver-Log "OS observation [before-dump] UIA Button 'Dump tree'."
                Trace a11y-tour-dump --message 'wrote tree'
                Invoke-AccessibilityCheck dump (Join-Path $env:YARD_HOME 'logs/a11y-tree.json')
            }
        }
    })
}
