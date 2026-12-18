function Assert-SettingsPage([string]$Phase = 'open', [string]$Search = 'Search settings', [string]$Value = '') {
    [void](Wait-Observation "Settings page $Phase" {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $rows = @(Get-RawUiaDescendants $script:yardWindow | ForEach-Object {
            $current = $_.Current
            $pattern = Get-Pattern $_ ([System.Windows.Automation.ValuePattern]::Pattern)
            $textPattern = Get-Pattern $_ ([System.Windows.Automation.TextPattern]::Pattern)
            [pscustomobject]@{ name = $current.Name; role = $current.ControlType.ProgrammaticName
                focused = $current.HasKeyboardFocus; value = $(if ($pattern) { $pattern.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' }) }
        })
        $path = Join-Path $caseDir "settings-$Phase-uia.json"
        ConvertTo-Json -InputObject $rows -Depth 5 | Set-Content -Encoding UTF8 $path
        $arguments = @($path, $Phase, $Search)
        if ($Value) { $arguments += $Value }
        & python (Join-Path $PSScriptRoot checks.py) @arguments
        $LASTEXITCODE -eq 0
    })
}
