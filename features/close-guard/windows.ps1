$closeChecks = Join-Path $PSScriptRoot checks.py

function Invoke-CloseCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python $closeChecks @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    $output
}

function Read-CloseScreen([string]$Image, [string[]]$Expected, [IntPtr]$Handle, [int]$Seconds = 10) {
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        try {
            if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
                throw "Cannot read the card in background HWND $Handle."
            }
            Capture $Image $window
            $output = Invoke-CloseCheck screen $tesseract (Join-Path $caseDir "$Image.png") @Expected
            Driver-Log "$Image.png observed $($Expected -join ', ') in HWND $Handle"
            return $output
        } catch {
            $lastError = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt $Seconds)
    throw $lastError
}

function Click-CloseCard([string]$Image, [string]$Label, [IntPtr]$Handle) {
    Focus-Window $Handle
    $point = Read-CloseScreen $Image @($Label) $Handle
    if ($point -notmatch '^(\d+) (\d+)$') { throw "No unique screen location for $Label" }
    $x = [int]$Matches[1]
    $y = [int]$Matches[2]
    $window = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
    $area = $window.Current.BoundingRectangle
    $pixels = [Drawing.Rectangle]::FromLTRB([int]$area.Left, [int]$area.Top, [int]$area.Right, [int]$area.Bottom)
    $origin = ([Drawing.Rectangle]::Intersect([System.Windows.Forms.SystemInformation]::VirtualScreen, $pixels)).Location
    if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
        throw "YARD HWND $Handle lost focus before clicking $Label."
    }
    # Give GPUI time to process the pointer entering the card button.
    if (-not [DesktopInput]::SetCursorPos(($origin.X + $x), ($origin.Y + $y))) { throw 'SetCursorPos failed.' }
    Start-Sleep -Milliseconds 150
    if ([DesktopInput]::GetForegroundWindow() -ne $Handle) {
        throw "YARD HWND $Handle lost focus before clicking $Label."
    }
    [DesktopInput]::ClickWithSendInput(($origin.X + $x), ($origin.Y + $y))
    Driver-Log "Clicked $Label at ($x, $y) relative to HWND $Handle"
}

function Edit-CloseWindow([string]$Image, [IntPtr]$Handle, [int]$Minimum) {
    Focus-Window $Handle
    Read-CloseScreen "$Image-ready" @('Edit', 'New window', 'ready') $Handle | Out-Null
    Click-CloseCard "$Image-edit" Edit $Handle
    try {
        Read-CloseScreen "$Image-edited" @('edited') $Handle 3 | Out-Null
    } catch {
        # A click after switching between the two windows can land without
        # triggering Edit. Retry only after observing the original card state.
        Driver-Log "Edit in HWND $Handle did not show 'edited': $($_.Exception.Message)"
        Focus-Window $Handle
        Read-CloseScreen "$Image-ready-after-click" @('ready', '!edited') $Handle 3 | Out-Null
        Click-CloseCard "$Image-edit-retry" Edit $Handle
        Read-CloseScreen "$Image-edited-retry" @('edited') $Handle | Out-Null
    }
    Trace window-edited --field extension=close_tour --field edited=True --minimum $Minimum
}

function Send-CloseWindow {
    $script:app.Refresh()
    if (-not $script:app.CloseMainWindow()) { throw 'Unable to send WM_CLOSE to the YARD main window.' }
    Driver-Log 'Sent WM_CLOSE using CloseMainWindow.'
}

function Send-CloseQuit([IntPtr]$Handle) {
    Focus-Window $Handle
    [System.Windows.Forms.SendKeys]::SendWait('^q')
    Driver-Log "Sent Ctrl+Q from HWND $Handle."
}

function Wait-CloseExit {
    if (-not $script:app.WaitForExit(15000)) { throw 'YARD did not exit within 15 seconds.' }
    if ($script:app.ExitCode -ne 0) { throw "YARD exited with $($script:app.ExitCode)." }
    Driver-Log 'YARD exited successfully.'
}

function Answer-ClosePrompt([string]$Image, [string]$Answer) {
    # GPUI uses Warning for the TaskDialog caption and the question for its main instruction.
    $dialog = Wait-Observation 'YARD Save changes? TaskDialog' {
        $candidate = Native-Dialog Warning
        if ($candidate -and (Find-Element $candidate @{ Name = 'Save changes?'; IsOffscreen = $false })) {
            $candidate
        }
    }
    $dialogHandle = [IntPtr]$dialog.Current.NativeWindowHandle
    Capture $Image $dialog
    Write-UiaTree $dialog "$Image-uia.csv"
    $selected = $null
    foreach ($label in @('Save', "Don't Save", 'Cancel')) {
        $button = Wait-Observation "visible TaskDialog button '$label'" {
            # The TaskDialog provider exposes command buttons as CCPushButton panes.
            Find-Element $dialog @{ Name = $label; ClassName = 'CCPushButton'; IsOffscreen = $false }
        }
        if ($label -eq $Answer) { $selected = $button }
    }
    Focus-Window $dialogHandle
    Invoke-Element $selected
    Driver-Log "Answered '$Answer' in the Save changes? TaskDialog."
    $processId = $script:app.Id
    [void](Wait-Observation "TaskDialog HWND $dialogHandle to close" {
        $dialogHandle -notin [DesktopInput]::TopLevelWindows($processId)
    })
}

function Find-SecondCloseWindow([IntPtr]$First) {
    Wait-Observation 'second visible YARD window' {
        foreach ($candidate in [DesktopInput]::TopLevelWindows($script:app.Id)) {
            if ($candidate -eq $First) { continue }
            $window = [System.Windows.Automation.AutomationElement]::FromHandle($candidate)
            if ($window.Current.ClassName -eq 'Zed::Window') { return $candidate }
        }
    }
}

function Invoke-CloseCase([string]$Name) {
    $caseHome = Join-Path $caseDir home
    $tour = if ($Name -eq 'cancel-mode') { 'cancel' } else { 'on' }
    if ($Name -eq 'turned-off') { Invoke-CloseCheck prepare $caseHome }
    Start-Yard $feature.tour $tour
    $first = $script:yardHandle
    switch ($Name) {
        edit {
            Edit-CloseWindow first $first 1
        }
        { $_ -in 'close-cancel', 'close-save-last' } {
            Edit-CloseWindow first $first 1
            Send-CloseWindow
            Answer-ClosePrompt close-prompt Cancel
            Trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=close_tour
            Focus-Window $first
            Read-CloseScreen after-cancel @('edited', '!Save changes?') $first | Out-Null
            if ($Name -eq 'close-save-last') {
                Send-CloseWindow
                Answer-ClosePrompt retry-prompt Save
                Wait-CloseExit
                Trace close-tour-save --field delayed=True --message saving --level DEBUG
                Invoke-CloseCheck verify $caseHome $Name | ForEach-Object { Driver-Log $_ }
            }
        }
        quit-two-windows {
            Read-CloseScreen before-new @('ready') $first | Out-Null
            Click-CloseCard new-window 'New window' $first
            $second = Find-SecondCloseWindow $first
            Edit-CloseWindow first $first 1
            Edit-CloseWindow second $second 2
            Send-CloseQuit $second
            Answer-ClosePrompt first-quit-focused "Don't Save"
            Answer-ClosePrompt first-quit-other Cancel
            Trace app-quit --message cancelled --level INFO
            Focus-Window $first
            Read-CloseScreen first-still-open @('edited', '!Save changes?') $first | Out-Null
            Focus-Window $second
            Read-CloseScreen second-still-open @('edited', '!Save changes?') $second | Out-Null
            Send-CloseQuit $second
            Answer-ClosePrompt retry-quit-focused "Don't Save"
            Answer-ClosePrompt retry-quit-other "Don't Save"
            Wait-CloseExit
            Trace app-quit --message quitting --level DEBUG
            Invoke-CloseCheck verify $caseHome $Name | ForEach-Object { Driver-Log $_ }
        }
        cancel-mode {
            Send-CloseWindow
            Trace close-tour-guard --field intent=CloseWindow --message 'always cancelling' --level INFO
            Trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=close_tour
            Focus-Window $first
            Read-CloseScreen after-close @('!Save changes?') $first | Out-Null
            Send-CloseQuit $first
            Trace close-tour-guard --field intent=Quit --message 'always cancelling' --level INFO
            Trace app-quit --message cancelled --level INFO
            Focus-Window $first
            Read-CloseScreen after-quit @('!Save changes?') $first | Out-Null
        }
        turned-off {
            Trace extension-init --field extension=close_tour --message 'turned off' --level INFO
            Read-CloseScreen off @('!New window', '!Edit', '!Save', '!Save changes?') $first | Out-Null
            Send-CloseWindow
            Wait-CloseExit
            Invoke-CloseCheck verify $caseHome $Name | ForEach-Object { Driver-Log $_ }
        }
    }
}

function Run-FeatureCase([string]$Name) {
    if ($Name -ne 'no-errors') {
        [void](Run-Case $Name { Invoke-CloseCase $Name })
    }
}
