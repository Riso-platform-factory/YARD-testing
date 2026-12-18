$secretsChecks = Join-Path $PSScriptRoot checks.py

function Invoke-SecretsCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $secretsChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    $output
}

function Read-SecretsScreen([string]$Image, [string]$Mode, [string[]]$Expected = @()) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            if ([DesktopInput]::GetForegroundWindow() -ne $script:yardHandle) {
                throw 'YARD lost focus before the card screenshot.'
            }
            Capture $Image $script:yardWindow
            return Invoke-SecretsCheck screen $tesseract (Join-Path $caseDir "$Image.png") $Mode @Expected
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    throw $lastError
}

function Trace-Secrets {
    Trace secret --field extension=secrets_tour @args
}

function Start-Secrets {
    Start-Yard $feature.tour '1'
    Click-Yard 'Start clean'
    Trace-Secrets --field op=delete --message deleted
    Read-SecretsScreen buttons card
}

function Invoke-SecretsAction([string]$Step, [string]$Label, [string]$Result, [string[]]$TraceOptions) {
    Focus-Window $script:yardHandle
    $point = Read-SecretsScreen "$Step-button" button @($Label)
    if ($point -notmatch '^(\d+) (\d+)$') { throw "No unique screen location for $Label." }
    $x = [int]$Matches[1]
    $y = [int]$Matches[2]
    $area = $script:yardWindow.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $origin = ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
    if (-not [DesktopInput]::SetCursorPos(($origin.X + $x), ($origin.Y + $y))) { throw 'SetCursorPos failed.' }
    Start-Sleep -Milliseconds 150
    if ([DesktopInput]::GetForegroundWindow() -ne $script:yardHandle) {
        throw "YARD lost focus before clicking $Label."
    }
    [DesktopInput]::ClickWithSendInput(($origin.X + $x), ($origin.Y + $y))
    Trace-Secrets @TraceOptions
    Read-SecretsScreen "$Step-result" status @($Result)
    Driver-Log "Clicked '$Label' and observed '$Result' in $Step-result.png."
}

function Read-SecretsStore {
    Invoke-SecretsCheck store windows @args
}

function Stop-Secrets {
    Focus-Window $script:yardHandle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD did not exit within 15 seconds after Ctrl+Q.' }
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with $($script:app.ExitCode)." }
    Driver-Log 'YARD exited successfully after Ctrl+Q.'
}

function Confirm-SecretsRestart {
    $caseDir = Join-Path $caseDir restart
    New-Item -ItemType Directory -Path $caseDir -Force | Out-Null
    Start-Secrets
    $observation = Read-SecretsStore 0
    Stop-Secrets
    $observation
}

function Invoke-SecretsCase([string]$Name) {
    # Construct the separator without requiring a BOM in Windows PowerShell 5.1.
    $dot = [char]0x00B7
    Start-Secrets
    switch ($Name) {
        'round-trip' {
            Invoke-SecretsAction set Set Ok @('--field', 'op=set', '--message', 'stored')
            Driver-Log (Read-SecretsStore 1)
            Invoke-SecretsAction get Get "16 bytes $dot first tour value" @('--field', 'op=get', '--message', 'read', '--event-field', 'found=True')
            Invoke-SecretsAction overwrite Overwrite Ok @('--field', 'op=set', '--message', 'stored', '--minimum', '2')
            Driver-Log (Read-SecretsStore 1)
            Invoke-SecretsAction get-replacement Get "22 bytes $dot replacement tour value" @('--field', 'op=get', '--message', 'read', '--event-field', 'found=True', '--minimum', '2')
            Invoke-SecretsAction delete Delete Ok @('--field', 'op=delete', '--message', 'deleted', '--minimum', '2')
            Driver-Log (Read-SecretsStore 0)
            Invoke-SecretsAction get-missing Get 'no entry' @('--field', 'op=get', '--message', 'read', '--event-field', 'found=False')
            Invoke-SecretsAction delete-missing Delete Ok @('--field', 'op=delete', '--message', 'deleted', '--minimum', '3')
        }
        'refusals' {
            Driver-Log (Read-SecretsStore 0)
            Invoke-SecretsAction too-large 'Set 2561 bytes' "TooLarge $dot secret too large" @('--field', 'op=set', '--level', 'INFO', '--message', 'refused', '--event-field', 'reason=secret too large')
            Driver-Log (Read-SecretsStore 0)
            Invoke-SecretsAction invalid-key 'Set invalid key' "InvalidKey $dot invalid secret key" @('--field', 'op=set', '--level', 'INFO', '--message', 'refused', '--event-field', 'reason=invalid secret key')
            Driver-Log (Read-SecretsStore 0)
        }
        'cleanup' {
            Invoke-SecretsAction set Set Ok @('--field', 'op=set', '--message', 'stored')
            Driver-Log (Read-SecretsStore 1)
            Stop-Secrets
            $observed = Read-SecretsStore 0 1
            Driver-Log $observed
            if ($observed -like '*count = 1') {
                Driver-Log (Confirm-SecretsRestart)
                Driver-Log 'Cleanup completed at the next start.'
            } else {
                Driver-Log 'Cleanup completed at normal quit.'
            }
            return
        }
    }
    Stop-Secrets
}

function Run-FeatureCase([string]$Name) {
    if ($Name -ne 'privacy') {
        [void](Run-Case $Name { Invoke-SecretsCase $Name })
    }
}
