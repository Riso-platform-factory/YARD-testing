$toggleChecks = Join-Path $PSScriptRoot checks.py

function Invoke-ToggleCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $toggleChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    $output
}

function Write-ToggleSettings([string]$Setting) {
    Invoke-ToggleCheck settings $caseHome $Setting | Out-Null
}

function Read-ToggleScreen([string]$Image, [string[]]$Expected) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            Capture $Image $script:yardWindow
            $output = @(Invoke-ToggleCheck screen $tesseract (Join-Path $caseDir "$Image.png") @Expected)
            Driver-Log "$Image.png: checked $($Expected -join ', ')"
            $points = $output -match '^\d+ \d+( \d+ \d+)*$'
            if ($points) { ($points -split ' ') | ForEach-Object { [int]$_ } }
            return
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $lastError
}

function Get-ToggleCaptureOrigin {
    $area = $script:yardWindow.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
}

function Send-ToggleKey([string]$Keys) {
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait($Keys)
    Driver-Log "Sent $Keys to YARD HWND $script:yardHandle"
}

function Invoke-ToggleDrag {
    try {
        $points = @(Read-ToggleScreen drag-targets @('Toggle note', 'Drop note here'))
        $origin = Get-ToggleCaptureOrigin
        if ($points.Count -ne 4) { throw 'The screenshot did not yield two drag endpoints.' }
        Focus-Window $script:yardHandle
        [DesktopInput]::Drag(($origin.X + $points[0]), ($origin.Y + $points[1]),
            ($origin.X + $points[2]), ($origin.Y + $points[3]))
        Driver-Log "Dragged note via SendInput at window-relative coordinates $($points -join ', ')"
    } catch {
        throw [DesktopInputUnavailableException]::new("Windows could not locate or deliver the drag: $_")
    }
}

function Send-ToggleUrl([string]$Url) {
    $script:other = Start-Process $exe -ArgumentList @('dev', $Url) -WorkingDirectory $source -PassThru `
        -RedirectStandardOutput (Join-Path $caseDir second-stdout.log) `
        -RedirectStandardError (Join-Path $caseDir second-stderr.log)
    $null = $script:other.Handle
    if (-not $script:other.WaitForExit(15000)) { throw 'The second YARD instance did not exit.' }
    $script:other.WaitForExit()
    if ($script:other.ExitCode -ne 0) { throw "The second YARD instance exited with $($script:other.ExitCode)." }
    Trace instance-request --message received --event-field urls=1
}

function Run-ToggleCase {
    $url = 'yard://toggle_tour/hello'
    switch ($Name) {
        { $_ -in 'layout-run2-off', 'url-off' } { Write-ToggleSettings off }
        layout-run3-on { Write-ToggleSettings on }
        { $_ -in 'unknown-name', 'invalid-value', 'palette-off' } { Write-ToggleSettings $Name }
    }
    Start-Yard $feature.tour on

    switch ($Name) {
        layout-run1 {
            Read-ToggleScreen initial @('Toggle note', 'Hide aside', 'Extension toggle') | Out-Null
            Send-ToggleKey '^%c'
            Trace toggle-tour-count --message counted --event-field count=1
            Invoke-ToggleDrag
            Trace layout-op --field op=move --field node=toggle-note
            Read-ToggleScreen moved @('Extension toggle', 'Toggle note', '!Drop note here') | Out-Null
        }
        layout-run2-off {
            Read-ToggleScreen off @('Toggle note', 'Hide aside', '!Extension toggle') | Out-Null
            Send-ToggleKey '^%c'
            $points = @(Read-ToggleScreen hide-target @('Hide aside'))
            if ($points.Count -ne 2) { throw 'The screenshot did not yield the Hide aside button coordinates.' }
            $origin = Get-ToggleCaptureOrigin
            [DesktopInput]::ClickWithSendInput(($origin.X + $points[0]), ($origin.Y + $points[1]))
            Read-ToggleScreen hidden @('Toggle note', '!Hide aside', '!Extension toggle') | Out-Null
        }
        layout-run3-on {
            Read-ToggleScreen restored @('Extension toggle', 'Toggle note', '!Hide aside', '!Drop note here') | Out-Null
        }
        { $_ -in 'unknown-name', 'invalid-value' } {
            Read-ToggleScreen loaded @('Extension toggle', 'Toggle note', 'Hide aside') | Out-Null
        }
        change-while-running {
            Read-ToggleScreen initial @('Extension toggle', 'Toggle note') | Out-Null
            Write-ToggleSettings off
            Trace extensions-setting-changed --message 'applies at the next start' --level INFO
            Read-ToggleScreen still-on @('Extension toggle', 'Toggle note') | Out-Null
            Send-ToggleKey '^%c'
            Trace toggle-tour-count --message counted --event-field count=1
            Write-ToggleSettings explicit-on
            Trace settings-reload --minimum 2
            Read-ToggleScreen after-no-effective-change @('Extension toggle', 'Toggle note') | Out-Null
        }
        palette-off {
            Read-ToggleScreen before-shortcut @('Extension toggle', 'Toggle note') | Out-Null
            Send-ToggleKey '^+p'
            Start-Sleep -Seconds 1
            Read-ToggleScreen after-shortcut @('Extension toggle', 'Toggle note', '!Execute a command') | Out-Null
        }
        url-on {
            Read-ToggleScreen before-url @('Extension toggle', 'last URL: none') | Out-Null
            Send-ToggleUrl $url
            Read-ToggleScreen after-url @('Extension toggle', $url) | Out-Null
        }
        url-off {
            Read-ToggleScreen before-url @('Toggle note', 'Hide aside', '!Extension toggle') | Out-Null
            Send-ToggleUrl $url
            Trace url-open --message refused --level INFO --event-field 'reason=no such extension'
            Read-ToggleScreen after-url @('Toggle note', 'Hide aside', '!Extension toggle') | Out-Null
        }
    }

    Send-ToggleKey '^q'
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD did not quit after Ctrl+Q.' }
    $script:app.WaitForExit()
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with $($script:app.ExitCode)." }
    foreach ($line in @(Invoke-ToggleCheck verify $caseHome $Name)) { Driver-Log "$line" }
}

function Run-FeatureCase([string]$Name) {
    $directory = Join-Path $results $Name
    $previous = switch ($Name) {
        layout-run2-off { 'layout-run1' }
        layout-run3-on { 'layout-run2-off' }
    }
    if ($previous) {
        $prerequisite = Join-Path $results "$previous/result.txt"
        if (-not (Test-Path $prerequisite) -or (Get-Content -LiteralPath $prerequisite -TotalCount 1) -ne 'PASS') {
            Write-Result $directory BLOCKED "The same-home prerequisite $previous did not pass. See its evidence."
            return
        }
    }
    $sharedHome = $Name -like 'layout-run*'
    $caseHome = if ($sharedHome) { Join-Path $results 'extension-toggle-layout/home' } else { Join-Path $directory home }
    [void](Run-Case $Name { Run-ToggleCase })
    if ($sharedHome) {
        try { Invoke-ToggleCheck archive $caseHome (Join-Path $directory home) | Out-Null }
        catch { Write-Result $directory FAIL "Could not archive the run-specific logs and saved files. $_" }
    }
}
