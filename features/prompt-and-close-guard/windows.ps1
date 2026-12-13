function Get-GuardDialog([string]$Button) {
    Wait-Observation "native TaskDialog containing $Button" {
        $handle = [DesktopInput]::FindWindow($script:app.Id, '#32770', '')
        if ($handle -eq [IntPtr]::Zero) { return }
        $dialog = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
        if (Find-Element $dialog @{ Name = $Button; ControlType = $buttonType }) { $dialog }
    }
}

function Invoke-GuardAnswer($Dialog, [string]$Label) {
    $button = Wait-Observation "TaskDialog answer $Label" {
        Find-Element $Dialog @{ Name = $Label; ControlType = $buttonType; IsOffscreen = $false }
    }
    Invoke-DialogButton $button
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $helper = Join-Path $PSScriptRoot '../features/prompt-and-close-guard/checks.py'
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
                $input = Wait-Observation 'New task edit' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-Element $script:yardWindow @{ Name = 'New task'; ControlType = [System.Windows.Automation.ControlType]::Edit }
                }
                $input.SetFocus()
                [Windows.Forms.SendKeys]::SendWait('runner draft 81')
                [void](Wait-Observation 'typed draft' { (Get-EditValue $input) -ceq 'runner draft 81' })
                [Windows.Forms.SendKeys]::SendWait('%{F4}')
                $dialog = Get-GuardDialog 'Keep Draft'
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
                Capture draft-kept
                Focus-Window $script:yardHandle
                [Windows.Forms.SendKeys]::SendWait('%{F4}')
                $dialog = Get-GuardDialog 'Discard'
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
                $dialog = Get-GuardDialog 'Cancel Jobs and Quit'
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
                    Trace pdf-export --message 'export finished' --level DEBUG --event-field result=saved
                    Read-Card saved @('Saved, 18 pages') -Phrase
                    if ($script:app.HasExited) { throw 'Keep Open exited the app' }
                    Focus-Window $script:yardHandle
                    [Windows.Forms.SendKeys]::SendWait('^q')
                }
                if (-not $script:app.WaitForExit(25000)) { throw 'Quit did not settle the export' }
                $script:app.WaitForExit()
                if ($script:app.ExitCode -ne 0) { throw 'Application exited unsuccessfully' }
                $script:app = $null
            }
            & python $helper $Name (Join-Path $caseDir home) $temporary windows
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
