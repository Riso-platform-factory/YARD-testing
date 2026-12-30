$uncleanChecks = Join-Path $PSScriptRoot checks.py

function Invoke-UncleanCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $uncleanChecks @args 2>&1
    $code = $LASTEXITCODE
    if ($output) { Driver-Log ($output -join ' ') }
    if ($code -ne 0) { throw ($output -join ' ') }
    return ($output -join "`n")
}

function Run-UncleanExitCase([string]$Name) {
    $homeDir = Join-Path $caseDir home

    # Launch A: wait for window, verify running marker, then force-kill with taskkill /F.
    Start-Yard $feature.tour ''
    $prevMarker = (Invoke-UncleanCheck marker $homeDir).Trim()
    Set-Content -LiteralPath (Join-Path $caseDir 'launch-a-running.txt') -Encoding ASCII -Value $prevMarker
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/yard.running') -Destination (Join-Path $caseDir 'launch-a.running') -Force
    $killPid = $script:app.Id
    $ErrorActionPreference = 'Continue'
    $killOutput = & taskkill /F /PID $killPid 2>&1
    $killCode = $LASTEXITCODE
    if ($killOutput) { Driver-Log ($killOutput -join ' ') }
    if ($killCode -ne 0) { throw "taskkill /F /PID $killPid failed with exit code $killCode." }
    if (-not $script:app.WaitForExit(15000)) { throw "Killed launch A (PID $killPid) did not exit." }
    $script:app.Dispose()
    $script:app = $null
    Driver-Log "Killed launch A (PID $killPid) with taskkill /F ($prevMarker)."

    # Launch B: verify unclean-exit WARN and new running marker, then quit normally.
    Start-Yard $feature.tour ''
    $state = @{ error = '' }
    try {
        [void](Wait-Observation 'launch B unclean-exit WARN and running marker' {
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $uncleanChecks launch-b $homeDir $prevMarker 2>&1
            if ($LASTEXITCODE -eq 0) {
                Driver-Log ($output -join ' ')
                return $true
            }
            $state.error = $output -join ' '
            return $false
        } 10)
    } catch {
        throw "$($_.Exception.Message) $($state.error)"
    }
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/yard.log') -Destination (Join-Path $caseDir 'launch-b-yard.log') -Force
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'Launch B did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null
    [void](Invoke-UncleanCheck after-b $homeDir)
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/lifecycle.jsonl') -Destination (Join-Path $caseDir 'launch-b-lifecycle.jsonl') -Force

    # Launch C: start and quit normally; no unclean-exit WARN in C's log lines.
    Start-Yard $feature.tour ''
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'Launch C did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null
    [void](Invoke-UncleanCheck launch-c $homeDir)
    Driver-Log 'Observed unclean-exit warning on B and clean exit on B and C.'
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-UncleanExitCase $Name })
}
