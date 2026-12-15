function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        if ($Name -match '(shell-tests|sample-tests|profile-lock)$') {
            # Windows PowerShell 5.1 projects native stderr (including Cargo
            # progress) as ErrorRecord; only the command's exit status decides.
            $ErrorActionPreference = 'Continue'
            & python (Join-Path $PSScriptRoot sample-checks.py) $Matches[1] $source *>> (Join-Path $caseDir checks.txt)
            $testExit = $LASTEXITCODE
            $ErrorActionPreference = 'Stop'
            if ($testExit -ne 0) { throw "Cargo tests failed (exit $testExit)" }
            return
        }
        Start-Yard $feature.tour ''
        Read-Card sample @('Pocket Tasks')
        # Querying UIA activates GPUI accessibility; its first reply may only
        # contain the window. Require all three buttons after the next frame.
        [void](Wait-Observation 'native Minimize, Maximize and Close captions' {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            foreach ($label in @('Minimize', 'Maximize', 'Close')) {
                if (-not (Find-YardButton $script:yardWindow $label)) { return }
            }
            $true
        })
        Write-UiaTree $script:yardWindow 'native-chrome-uia.csv' -Raw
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
            $null = $script:other.Handle
            Wait-ForwardedYardExit $script:other
            Trace instance-request
            if ($script:app.HasExited) { throw 'First process exited' }
            & python (Join-Path $PSScriptRoot sample-checks.py) unchanged (Join-Path $caseDir home) --evidence $saved
            if ($LASTEXITCODE -ne 0) { throw 'Saved files changed after second launch' }
        }
        Capture sample-final
        $closeAfter = @(Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl)).Count
        $pattern = Get-Pattern $script:yardWindow ([System.Windows.Automation.WindowPattern]::Pattern)
        $pattern.Close()
        [void](Wait-Observation 'original sample window closed' {
            $script:app.Refresh()
            $script:app.HasExited -or [DesktopInput]::FindWindow($script:app.Id, 'Zed::Window', '') -eq [IntPtr]::Zero
        })
        $closePolicy = & python (Join-Path $PSScriptRoot sample-checks.py) close-policy (Join-Path $caseDir home) --after $closeAfter
        if ($LASTEXITCODE -ne 0) { throw 'Missing fresh last-window Close decision' }
        if ($closePolicy -ceq 'resident') {
            # Close can leave the real tray-backed process resident. Prove this
            # policy, reopen that same PID through forwarding, then test Quit.
            Trace last-window-closed --field keep_alive=True
            $script:other = Start-Process (Join-Path $env:CARGO_TARGET_DIR 'debug/pocket_tasks.exe') -WorkingDirectory $source -PassThru -RedirectStandardOutput (Join-Path $caseDir reopen-stdout.log) -RedirectStandardError (Join-Path $caseDir reopen-stderr.log)
            $null = $script:other.Handle
            Wait-ForwardedYardExit $script:other
            $script:yardHandle = Wait-Observation 'reopened window in the resident sample process' {
                $handle = [DesktopInput]::FindWindow($script:app.Id, 'Zed::Window', '')
                if ($handle -ne [IntPtr]::Zero) { $handle }
            }
            Focus-Window $script:yardHandle
            [Windows.Forms.SendKeys]::SendWait('^q')
        }
        if (-not $script:app.WaitForExit(15000)) { throw 'Sample failed to quit cleanly' }
        $script:app.WaitForExit()
        $exitCode = $script:app.ExitCode
        Driver-Log "Sample Quit exit code: $exitCode"
        if ($null -eq $exitCode -or $exitCode -ne 0) { throw "Sample failed to quit cleanly (exit '$exitCode')" }
    })
}
