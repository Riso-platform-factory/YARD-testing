function Assert-SettingsPage([string]$Phase = 'open', [string]$Search = 'Search settings', [string]$Value = '') {
    $state = @{ error = '' }
    try {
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
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 (Join-Path $PSScriptRoot checks.py) @arguments 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
}
