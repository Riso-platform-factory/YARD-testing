function Run-AppLifecycleCase([string]$Name) {
    $policy = 'PlatformDefault'
    $tour = switch ($Name) {
        lifecycle-quit { $policy = 'Quit'; 'quit' }
        lifecycle-keep-alive { 'keep-alive' }
        default { '' }
    }
    Start-Yard $feature.tour $tour
    if ($tour -eq 'quit') { Trace last-window-policy-set --field policy=Quit }
    if ($tour -eq 'keep-alive') { Trace keep-alive-set --field extension=lifecycle_tour --field keep_alive=True }
    Capture before-close $script:yardWindow
    if (-not $script:app.CloseMainWindow()) { throw 'Could not close the original window.' }
    if ($tour -eq 'keep-alive') {
        Trace last-window-closed --field "policy=$policy" --field keep_alive=True --message 'staying alive'
        $null = Wait-Observation 'windowless original YARD process' {
            $script:app.Refresh()
            if ($script:app.HasExited) { throw 'YARD exited under keep-alive.' }
            [DesktopInput]::FindWindow($script:app.Id, 'Zed::Window', '') -eq [IntPtr]::Zero
        }
        Capture windowless
        $script:other = Start-Process $exe -ArgumentList 'dev' -WorkingDirectory $source -PassThru `
            -RedirectStandardOutput (Join-Path $caseDir second-stdout.log) `
            -RedirectStandardError (Join-Path $caseDir second-stderr.log)
        if (-not $script:other.WaitForExit(15000) -or $script:other.ExitCode -ne 0) { throw 'Second launch did not exit successfully.' }
        Trace instance-request --message received --event-field paths=0 --event-field urls=0
        Trace app-reopen --field windows=0 --message 'restoring last window'
        $handle = Wait-Observation 'reopened window in the original YARD process' {
            $found = [DesktopInput]::FindWindow($script:app.Id, 'Zed::Window', '')
            if ($found -ne [IntPtr]::Zero) { $found }
        } 15
        Focus-Window $handle
        Capture restored ([System.Windows.Automation.AutomationElement]::FromHandle($handle))
        [System.Windows.Forms.SendKeys]::SendWait('^q')
    } else {
        Trace last-window-closed --field "policy=$policy" --field keep_alive=False --message quitting
    }
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) { throw 'The original YARD process did not exit successfully.' }
    Driver-Log 'Observed clean exit of the original YARD process.'
}

function Run-FeatureCase([string]$Name) {
    if ($Name -like 'lifecycle-dock-*') {
        $directory = Join-Path $results $Name
        New-Item -ItemType Directory -Force $directory | Out-Null
        Write-Result $directory BLOCKED 'This PlatformDefault/Dock sequence is specific to macOS. Windows PlatformDefault exits when its last window closes.'
        return
    }
    [void](Run-Case $Name { Run-AppLifecycleCase $Name })
}
