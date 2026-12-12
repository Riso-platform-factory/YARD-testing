function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        if ($Name -match '(shell-tests|sample-tests)$') {
            & python (Join-Path $PSScriptRoot sample-checks.py) $Matches[1] $source *>> (Join-Path $caseDir checks.txt)
            if ($LASTEXITCODE -ne 0) { throw 'Headless tests failed' }
            return
        }
        Start-Yard $feature.tour ''
        Read-Card sample @('Pocket Tasks')
        Write-UiaTree $script:yardWindow 'native-chrome-uia.csv' -Raw
        foreach ($label in @('Minimize', 'Maximize', 'Close')) {
            $button = Find-YardButton $script:yardWindow $label
            if (-not $button) { throw "Native caption missing: $label" }
        }
        [Windows.Forms.SendKeys]::SendWait('^+n')
        Trace window-open --minimum 2
        $window = Wait-Observation 'second sample window' {
            $windows = @(Find-Elements $root $children @{ ProcessId = $script:app.Id })
            $windows | Where-Object { $_.Current.NativeWindowHandle -ne $script:yardHandle.ToInt32() } | Select-Object -First 1
        }
        $pattern = Get-Pattern $window ([System.Windows.Automation.WindowPattern]::Pattern)
        $pattern.Close()
        if ($Name -match 'two-process$') {
            Start-Sleep -Seconds 1
            $saved = Join-Path $caseDir saved-before.json
            & python (Join-Path $PSScriptRoot sample-checks.py) snapshot (Join-Path $caseDir home) --evidence $saved
            if ($LASTEXITCODE -ne 0) { throw 'Missing application saved files' }
            $script:other = Start-Process (Join-Path $env:CARGO_TARGET_DIR 'debug/pocket_tasks.exe') -WorkingDirectory $source -PassThru -RedirectStandardOutput (Join-Path $caseDir second-stdout.log) -RedirectStandardError (Join-Path $caseDir second-stderr.log)
            if (-not $script:other.WaitForExit(15000) -or $script:other.ExitCode -ne 0) { throw 'Second launch did not forward cleanly' }
            if ($script:app.HasExited) { throw 'First process exited' }
            & python (Join-Path $PSScriptRoot sample-checks.py) unchanged (Join-Path $caseDir home) --evidence $saved
            if ($LASTEXITCODE -ne 0) { throw 'Saved files changed after second launch' }
        }
        Capture sample-final
        $pattern = Get-Pattern $script:yardWindow ([System.Windows.Automation.WindowPattern]::Pattern)
        $pattern.Close()
        if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) { throw 'Sample failed to close cleanly' }
    })
}
