$dataChecks = Join-Path $PSScriptRoot checks.py
$dataNotes = @('Note 1 (done)', 'Note 2 (not done)')

function Invoke-DataCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $dataChecks @args 2>&1
    if ($LASTEXITCODE -eq 77) {
        throw [DesktopInputUnavailableException]::new(($output -join ' '))
    }
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    $output
}

function Read-DataScreen([string]$Image, [string[]]$Expected, $Handle = $script:yardHandle) {
    Focus-Window $Handle
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            $missingNote = $false
            $noteLabels = @($Expected | Where-Object { $_ -match '^!?Note [0-9]' })
            foreach ($label in $Expected) {
                $absent = $label.StartsWith('!')
                $text = if ($absent) { $label.Substring(1) } else { $label }
                $found = Find-YardButton $window $text -AnyControlType
                if (-not $absent -and $text -match '^Note [0-9]' -and -not $found) {
                    $missingNote = $true
                    continue
                }
                if (($absent -and $found) -or (-not $absent -and -not $found)) {
                    throw "UIA label expectation not met: $label"
                }
            }
            Capture $Image $window
            if ($noteLabels.Count) {
                Invoke-DataCheck screen $tesseract (Join-Path $caseDir "$Image.png") @noteLabels | Out-Null
            }
            if ($missingNote) { Invoke-DataCheck record-note $caseDir missing drawn | Out-Null }
            if ($script:dataAfterImage) {
                Copy-Item (Join-Path $caseDir "$Image.png") (Join-Path $caseDir "$($script:dataAfterImage).png")
                $script:dataAfterImage = $null
            }
            Driver-Log "$Image.png: UIA and drawn notes verified $($Expected -join ', ')"
            return
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    throw $lastError
}

function Click-DataButton([string]$Image, [string]$Label, $Handle = $script:yardHandle) {
    Focus-Window $Handle
    $button = Wait-Observation "enabled data button $Label" {
        $window = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
        $found = Find-YardButton $window $Label
        if ($found -and $found.Current.IsEnabled) { $found }
    }
    $invoke = Get-Pattern $button ([System.Windows.Automation.InvokePattern]::Pattern)
    if (-not $invoke) { throw "Data button has no InvokePattern: $Label" }
    $action = switch ($Label) { 'Add note' { 'add' }; 'Mark done' { 'done' }; Peek { 'peek' }; default { throw 'Unknown data action' } }
    $count = [int](Invoke-DataCheck request-count $caseHome $action)
    $invoke.Invoke()
    Trace "data-tour-$action" --message 'request finished' --minimum ($count + 1)
    $script:dataAfterImage = $Image
    Driver-Log "UIA invoked data button $Label"

}

function Stop-DataYard($Process, $Handle) {
    Focus-Window $Handle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $Process.WaitForExit(15000)) { throw "YARD PID $($Process.Id) did not quit after Ctrl+Q." }
    $Process.WaitForExit()
    if ($Process.ExitCode -ne 0) { throw "YARD PID $($Process.Id) exited with $($Process.ExitCode)." }
}

function Invoke-DataTwoProcesses {
    Read-DataScreen first-ready @('Database actions', 'ok', '!Note 1 (not done)') | Out-Null
    $options = @{
        ArgumentList = 'dev'; WorkingDirectory = $source; PassThru = $true
        RedirectStandardOutput = (Join-Path $caseDir second-stdout.log)
        RedirectStandardError = (Join-Path $caseDir second-stderr.log)
    }
    $script:other = Start-Process $exe @options
    $null = $script:other.Handle
    $second = Wait-Observation "YARD PID $($script:other.Id) exit or visible window" {
        $script:other.Refresh()
        if ($script:other.HasExited) { return 'exited' }
        $handle = [DesktopInput]::FindWindow($script:other.Id, 'Zed::Window', '')
        if ($handle -ne [IntPtr]::Zero) { $handle }
    } 25
    if ('exited' -eq $second) {
        $script:other.WaitForExit()
        if ($script:other.ExitCode -ne 0) { throw "Second YARD exited with $($script:other.ExitCode)." }
        Trace instance-request --message received --event-field urls=0
        Read-DataScreen first-after-handoff @('Database actions', 'ok') | Out-Null
        Click-DataButton first-add 'Add note'
        Read-DataScreen first-note @('Database actions', 'ok', 'Note 1 (not done)') | Out-Null
        Driver-Log 'Second launch handed over to the first and exited successfully.'
        return 'forwarded'
    }

    Read-DataScreen second-ready @('Database actions', 'ok') $second | Out-Null
    Click-DataButton first-add 'Add note'
    Read-DataScreen first-note @('Database actions', 'ok', 'Note 1 (not done)', '!Note 2 (not done)') | Out-Null
    Click-DataButton second-add 'Add note' $second
    Read-DataScreen second-notes @('Database actions', 'ok', 'Note 1 (not done)', 'Note 2 (not done)') $second | Out-Null
    Click-DataButton first-add-again 'Add note'
    Read-DataScreen first-notes @('Database actions', 'ok', 'Note 1 (not done)', 'Note 2 (not done)', 'Note 3 (not done)') | Out-Null
    Stop-DataYard $script:other $second
    Driver-Log 'Both windows observed notes written by the other process.'
    return 'concurrent'
}

function Invoke-DataCase {
    if ($Name -eq 'no-sql-in-logs') {
        Invoke-DataCheck private-logs $results | ForEach-Object { Driver-Log $_ }
        return
    }
    $script:dataAfterImage = $null
    Remove-Item (Join-Path $caseDir native-notes-missing), (Join-Path $caseDir notes-verified.json) -ErrorAction SilentlyContinue
    $mode = 'single'
    $tour = switch ($Name) {
        old-newer { 'old' }
        peek-refused { 'peek' }
        default { 'on' }
    }
    Invoke-DataCheck prepare $caseHome $Name | Out-Null
    $comparison = if ($Name -eq 'old-newer') { 'logical' } else { 'hashes' }
    $checkHashes = $Name -in 'old-newer', 'corrupt-file'
    if ($checkHashes) {
        $before = (Invoke-DataCheck $comparison $caseHome) -join "`n"
        Driver-Log "Before start $comparison SHA-256`n$before"
    }
    Start-Yard $feature.tour $tour

    switch ($Name) {
        notes-add {
            Read-DataScreen initial @('Database actions', 'ok', '!Note 1 (not done)', '!Note 1 (done)') | Out-Null
            Click-DataButton add-first 'Add note'
            Read-DataScreen first-note @('Database actions', 'ok', 'Note 1 (not done)') | Out-Null
            Click-DataButton add-second 'Add note'
            Read-DataScreen two-notes @('Database actions', 'ok', 'Note 1 (not done)', 'Note 2 (not done)') | Out-Null
            Click-DataButton mark-done 'Mark done'
            Read-DataScreen done (@('Database actions', 'ok', '!Note 1 (not done)', '!Note 3 (not done)') + $dataNotes) | Out-Null
        }
        { $_ -in 'notes-restart', 'toggle-on' } {
            Read-DataScreen restored (@('Database actions', 'ok') + $dataNotes) | Out-Null
        }
        peek-refused {
            Read-DataScreen before-peek (@('Database actions', 'ok') + $dataNotes) | Out-Null
            Click-DataButton peek-target Peek
            Read-DataScreen refused (@('Database actions', 'refused') + $dataNotes) | Out-Null
        }
        old-newer {
            Read-DataScreen newer @('Database actions', 'data is from a newer version') | Out-Null
        }
        toggle-off {
            Trace extension-init --field extension=data_tour --message 'turned off' --level INFO
            Read-DataScreen off @('!Database actions', '!Add note', '!Mark done') | Out-Null
        }
        corrupt-file {
            Read-DataScreen unavailable @('Database actions', 'unavailable') | Out-Null
            Click-DataButton unavailable-add 'Add note'
            Trace data-tour-add --message 'request finished' --event-field ok=False
            Read-DataScreen unavailable-first-result @('Database actions', 'unavailable') | Out-Null
            Start-Sleep -Milliseconds 1100
            Click-DataButton unavailable-add-again 'Add note'
            Trace data-tour-add --message 'request finished' --event-field ok=False --minimum 2
            Read-DataScreen still-unavailable @('Database actions', 'unavailable') | Out-Null
            if ((Test-Path (Join-Path $caseHome data/data.sqlite-wal)) -or
                (Test-Path (Join-Path $caseHome data/data.sqlite-shm))) {
                throw 'Corrupt database gained a sidecar while YARD was open.'
            }
        }
        two-processes { $mode = Invoke-DataTwoProcesses }
    }
    Stop-DataYard $script:app $script:yardHandle
    if ($checkHashes) {
        $after = (Invoke-DataCheck $comparison $caseHome) -join "`n"
        Driver-Log "After quit $comparison SHA-256`n$after"
        if ($before -cne $after) { throw "Database comparison ($comparison) changed." }
    }
    Invoke-DataCheck verify $caseHome $Name $caseDir $mode | ForEach-Object { Driver-Log $_ }
    Invoke-DataCheck known-notes $caseDir | ForEach-Object { Driver-Log $_ }
}

function Run-FeatureCase([string]$Name) {
    $directory = Join-Path $results $Name
    $previous = switch ($Name) {
        { $_ -in 'notes-restart', 'peek-refused', 'old-newer', 'toggle-off' } { 'notes-add' }
        toggle-on { 'toggle-off' }
    }
    if ($previous) {
        $prerequisite = Join-Path $results "$previous/result.txt"
        & python $dataChecks prerequisite (Split-Path -Parent $prerequisite)
        if ($LASTEXITCODE -ne 0) {
            Write-Result $directory BLOCKED "The same-home prerequisite $previous did not pass. See its evidence."
            return
        }
    }
    $sharedHome = $Name -notin 'corrupt-file', 'two-processes', 'no-sql-in-logs'
    $caseHome = if ($sharedHome) { Join-Path $results 'data-store-shared/home' } else { Join-Path $directory home }
    $lifecycle = $env:YARD_LIFECYCLE
    try {
        $env:YARD_LIFECYCLE = "$lifecycle,data_tour=trace,yard_data=trace"
        [void](Run-Case $Name { Invoke-DataCase })
    } finally {
        $env:YARD_LIFECYCLE = $lifecycle
    }
    if ($sharedHome) {
        try { Invoke-DataCheck archive $caseHome (Join-Path $directory home) | Out-Null }
        catch { Write-Result $directory FAIL "Could not archive the run-specific logs and settings. $_" }
    }
}
