function Get-TourSpec([string]$Name, [string]$Operation) {
    $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
    $value = & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name $Operation
    if ($LASTEXITCODE -ne 0) { throw 'Cannot read tour steps' }
    return $value
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Start-Yard $feature.tour (Get-TourSpec $Name value)
        Trace (Get-TourSpec $Name init)
        Read-Card initial @((Get-TourSpec $Name title))
        $index = 0
        $after = 0
        foreach ($line in @(Get-TourSpec $Name steps)) {
            $kind, $value = $line -split "`t", 2
            if ($kind -in @('click','focus','key','type')) {
                $after = @(Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl)).Count
            }
            switch ($kind) {
                click { Click-Yard $value }
                focus {
                    $element = Wait-Observation "named control $value" { Find-Element $script:yardWindow @{ Name = $value } }
                    $element.SetFocus()
                }
                key {
                    $keys = @{ 'ctrl+a' = '^a'; 'ctrl+c' = '^c'; 'Return' = '{ENTER}'; 'Escape' = '{ESC}'; 'Tab' = '{TAB}'; 'space' = ' '; 'Down' = '{DOWN}'; 'Right' = '{RIGHT}' }
                    if (-not $keys.ContainsKey($value)) { throw 'Unsupported portable key' }
                    [Windows.Forms.SendKeys]::SendWait($keys[$value])
                }
                type { [Windows.Forms.SendKeys]::SendWait($value) }
                screen { Read-Card "step-$index" @($value) -Phrase }
                trace {
                    $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
                    # Read JSON from the manifest, avoiding PowerShell 5.1 native
                    # argument quote stripping of an inline JSON object.
                    & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name check --home (Join-Path $caseDir home) --step $index --after $after
                    if ($LASTEXITCODE -ne 0) { throw 'Missing operation trace result' }
                }
                default { throw 'Unknown tour step' }
            }
            $index++
        }
        Capture final
        $manifest = Join-Path $PSScriptRoot "../features/$($feature.slug)/feature.json"
        & python (Join-Path $PSScriptRoot tour-case.py) $manifest $Name privacy --home (Join-Path $caseDir home)
        if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
    })
}
