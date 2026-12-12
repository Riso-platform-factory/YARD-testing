function Read-ManagedNode($Node) {
    $value = ''
    $editable = $false
    $pattern = $null
    if ($Node.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        $value = $pattern.Current.Value
        $editable = -not $pattern.Current.IsReadOnly
    }
    if (-not $value) {
        $legacy = $null
        if ($Node.TryGetCurrentPattern([System.Windows.Automation.LegacyIAccessiblePattern]::Pattern, [ref]$legacy)) {
            $value = $legacy.Current.Value
        }
    }
    $action = $false
    foreach ($kind in @([System.Windows.Automation.InvokePattern]::Pattern,
                        [System.Windows.Automation.TogglePattern]::Pattern,
                        [System.Windows.Automation.ExpandCollapsePattern]::Pattern,
                        [System.Windows.Automation.RangeValuePattern]::Pattern)) {
        $pattern = $null
        if ($Node.TryGetCurrentPattern($kind, [ref]$pattern)) { $action = $true }
    }
    $children = @()
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Node)
    while ($child) {
        $children += Read-ManagedNode $child
        $child = $walker.GetNextSibling($child)
    }
    return @{ name = $Node.Current.Name; description = $Node.Current.HelpText; value = $value
              role = $Node.Current.ControlType.ProgrammaticName; editable = $editable
              enabled = $Node.Current.IsEnabled; action = $action; children = @($children) }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $managedCase = $Name -replace '^managed-config-', ''
        $policy = Join-Path $source "examples/managed_config_tour/policies/$managedCase.json"
        $env:YARD_POLICY_FILE = $policy
        $helper = Join-Path $PSScriptRoot 'checks.py'
        function Observe-Managed([string]$View) {
            [void](Wait-Observation "managed-config accessibility $View" {
                $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                $file = Join-Path $caseDir "$View.json"
                Read-ManagedNode $root | ConvertTo-Json -Depth 100 | Set-Content -Encoding UTF8 $file
                & python $helper tree $managedCase $policy $file --view $View
                if ($LASTEXITCODE -eq 0) { return $true }
            })
        }
        try {
            Start-Yard $feature.tour $managedCase
            Trace managed-config-tour-init
            Observe-Managed card
            if ($managedCase -in @('locked', 'updates')) {
                if ($managedCase -eq 'locked') { Click-Yard 'Open settings' }
                else { [Windows.Forms.SendKeys]::SendWait('^,') }
                Trace settings-editor-open
                $sections = if ($managedCase -eq 'locked') { @('Theme', 'Network') } else { @('Updates') }
                foreach ($section in $sections) {
                    $item = Wait-Observation "settings section $section" {
                        Get-RawUiaDescendants $script:yardWindow | Where-Object {
                            $_.Current.Name -ceq $section -and $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::ListItem
                        } | Select-Object -First 1
                    }
                    Click-Element $item
                    Observe-Managed $section
                }
                [Windows.Forms.SendKeys]::SendWait('{ESC}')
                if ($managedCase -eq 'locked') {
                    Click-Yard 'Change theme mode'
                    Trace managed-config-tour-change --message "change refused" --level INFO --event-field reason=managed
                    Observe-Managed refusal
                }
            }
            Capture final
            Stop-TestProcess $script:app
            $script:app = $null
            & python $helper logs $managedCase $policy (Join-Path $caseDir home)
            if ($LASTEXITCODE -ne 0) { throw 'Managed-config log assertions failed' }
        } finally {
            Remove-Item Env:YARD_POLICY_FILE -ErrorAction SilentlyContinue
        }
    })
}
