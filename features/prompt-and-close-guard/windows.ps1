$promptChecks = Join-Path $PSScriptRoot 'checks.py'

function Get-GuardDialog([string[]]$Buttons) {
    Wait-Observation "native Warning TaskDialog containing $($Buttons -join ', ')" {
        $dialog = Native-Dialog Warning
        if (-not $dialog) { return }
        foreach ($label in $Buttons) {
            # The TaskDialog provider exposes command buttons as CCPushButton panes.
            if (-not (Find-Element $dialog @{ Name = $label; ClassName = 'CCPushButton'; IsOffscreen = $false })) {
                return
            }
        }
        $dialog
    }
}

function Invoke-GuardAnswer($Dialog, [string]$Label) {
    $dialogHandle = [IntPtr]$Dialog.Current.NativeWindowHandle
    $button = Wait-Observation "visible TaskDialog button '$Label'" {
        Find-Element $Dialog @{ Name = $Label; ClassName = 'CCPushButton'; IsOffscreen = $false }
    }
    Focus-Window $dialogHandle
    Invoke-Element $button
    Driver-Log "Answered '$Label' in the Warning TaskDialog."
    $processId = $script:app.Id
    [void](Wait-Observation "TaskDialog HWND $dialogHandle to close" {
        $dialogHandle -notin [DesktopInput]::TopLevelWindows($processId)
    })
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $oldTemp = $env:TEMP
        $oldTmp = $env:TMP
        $temporary = Join-Path $caseDir temp
        New-Item -ItemType Directory -Force $temporary | Out-Null
        $env:TEMP = $temporary
        $env:TMP = $temporary
        try {
            if ($Name -eq 'prompt-draft-return-discard') {
                $feature | Add-Member -NotePropertyName executable -NotePropertyValue pocket_tasks -Force
                Start-Yard $feature.tour ''
                Trace pocket-tasks-load --message 'loaded tasks' --level DEBUG
                $taskEdit = Wait-Observation 'New task edit' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-Element $script:yardWindow @{ Name = 'New task'; ControlType = [System.Windows.Automation.ControlType]::Edit }
                }
                $taskEdit.SetFocus()
                [Windows.Forms.SendKeys]::SendWait('runner draft 81')
                [void](Wait-Observation 'typed draft' { (Get-EditValue $taskEdit) -ceq 'runner draft 81' })
                [Windows.Forms.SendKeys]::SendWait('%{F4}')
                $dialog = Get-GuardDialog @('Keep Draft', 'Discard')
                Write-UiaTree $dialog draft-prompt.csv -Raw
                Capture draft-prompt $dialog
                # Inspection must not focus a button before Return chooses the default.
                [Windows.Forms.SendKeys]::SendWait('{ENTER}')
                [void](Wait-Observation 'TaskDialog dismissed and draft retained' {
                    $script:app.Refresh()
                    if ($script:app.HasExited) { throw 'Return exited Pocket Tasks' }
                    if ([DesktopInput]::FindWindow($script:app.Id, '#32770', '') -ne [IntPtr]::Zero) { return }
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    $edit = Find-Element $script:yardWindow @{ Name = 'New task'; ControlType = [System.Windows.Automation.ControlType]::Edit }
                    $edit -and (Get-EditValue $edit) -ceq 'runner draft 81'
                })
                Trace window-close-request --field intent=CloseWindow --message cancelled --level INFO --event-field extension=tasks
                Capture draft-kept
                Focus-Window $script:yardHandle
                [Windows.Forms.SendKeys]::SendWait('%{F4}')
                $dialog = Get-GuardDialog @('Keep Draft', 'Discard')
                Invoke-GuardAnswer $dialog 'Discard'
                [void](Wait-Observation 'Discard closed the window' {
                    $script:app.Refresh()
                    $script:app.HasExited -or [DesktopInput]::FindWindow($script:app.Id, 'Zed::Window', '') -eq [IntPtr]::Zero
                })
                Stop-TestProcess $script:app
                $script:app = $null
            } else {
                $feature.PSObject.Properties.Remove('executable')
                Start-Yard $feature.tour quit
                Trace printing-tour-init
                Click-Yard 'Export a long document'
                Trace job-submit
                Trace job-run
                Focus-Window $script:yardHandle
                [Windows.Forms.SendKeys]::SendWait('^q')
                $dialog = Get-GuardDialog @('Keep Open', 'Cancel Jobs and Quit', 'Wait and Quit')
                Write-UiaTree $dialog jobs-prompt.csv -Raw
                Capture jobs-prompt $dialog
                $answer = switch ($Name) {
                    'prompt-export-cancel' { 'Cancel Jobs and Quit' }
                    'prompt-export-wait' { 'Wait and Quit' }
                    'prompt-export-keep' { 'Keep Open' }
                    default { throw 'Unknown prompt case' }
                }
                Invoke-GuardAnswer $dialog $answer
                if ($Name -eq 'prompt-export-keep') {
                    Trace app-quit --message cancelled --level INFO
                    Trace pdf-export --message 'export finished' --level DEBUG --event-field result=saved
                    $status = Wait-Observation "UIA StatusBar 'Saved, 9 pages'" {
                        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                        $statusType = [System.Windows.Automation.ControlType]::StatusBar
                        $node = Find-Element $script:yardWindow @{ Name = 'Saved, 9 pages'; ControlType = $statusType; IsOffscreen = $false }
                        if ($node) { return $node }
                        Get-RawUiaDescendants $script:yardWindow | Where-Object {
                            $_.Current.Name -ceq 'Saved, 9 pages' -and -not $_.Current.IsOffscreen -and $_.Current.ControlType -eq $statusType
                        } | Select-Object -First 1
                    }
                    Driver-Log "UI Automation exposed $($status.Current.ControlType.ProgrammaticName) '$($status.Current.Name)'."
                    Capture saved $script:yardWindow
                    $script:app.Refresh()
                    if ($script:app.HasExited) { throw 'Keep Open exited the app' }
                    Focus-Window $script:yardHandle
                    [Windows.Forms.SendKeys]::SendWait('^q')
                }
                if (-not $script:app.WaitForExit(25000)) { throw 'Quit did not settle the export' }
                $script:app.WaitForExit()
                if ($script:app.ExitCode -ne 0) { throw 'Application exited unsuccessfully' }
                $script:app = $null
            }
            & python $promptChecks $Name (Join-Path $caseDir home) $temporary windows
            if ($LASTEXITCODE -ne 0) { throw 'Prompt/export evidence check failed' }
        } finally {
            $env:TEMP = $oldTemp
            $env:TMP = $oldTmp
            $feature.PSObject.Properties.Remove('executable')
            Remove-Item Env:POCKET_TASKS_HOME -ErrorAction SilentlyContinue
            Remove-Item Env:POCKET_TASKS_LIFECYCLE -ErrorAction SilentlyContinue
        }
    })
}
