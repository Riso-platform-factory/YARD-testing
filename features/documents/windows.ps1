. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")
$docChecks = Join-Path $PSScriptRoot checks.py

function Invoke-DocCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $docChecks @args 2>&1
    $code = $LASTEXITCODE
    if ($output) { Driver-Log ($output -join ' ') }
    if ($code -ne 0) { throw ($output -join ' ') }
}

function Wait-DocDraftsPhase([string]$Phase, [string]$HomeDir, [string]$Sentinel) {
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "documents drafts $Phase" {
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $docChecks drafts-check $Phase $HomeDir $Sentinel 2>&1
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
}

function Run-DocumentsWatchFolder([string]$Name) {
    $homeDir = Join-Path $caseDir home
    Start-Yard $feature.tour 'watch'
    Trace 'documents-tour-init'
    Read-Card initial @('Documents')
    Click-Yard 'Watch the note'
    Read-Card 'watch-started' @('Watching for native events') -Phrase
    Click-Yard 'Remove the folder'
    [void](Wait-Observation 'Folder removed status' {
        try { Read-Card 'folder-removed' @('Folder removed') -Phrase; return $true } catch { return $false }
    } 10)
    Click-Yard 'Make the folder again'
    [void](Wait-Observation 'Rescan status within 10s' {
        try { Read-Card 'folder-rescan' @('Rescan') -Phrase; return $true } catch { return $false }
    } 10)
    Click-Yard 'Change'
    [void](Wait-Observation 'Changed status' {
        try { Read-Card 'folder-changed' @('Changed') -Phrase; return $true } catch { return $false }
    } 10)
    Capture final
    Invoke-DocCheck watch-folder-check $homeDir
    $manifest = Join-Path $PSScriptRoot 'feature.json'
    & python -X utf8 (Join-Path $PSScriptRoot '../../scripts/tour-case.py') $manifest $Name privacy --home $homeDir
    if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
}

function Run-DocumentsDrafts([string]$Name) {
    $homeDir = Join-Path $caseDir home
    $sentinel = 'yard-draft-runner-check'

    # Launch A: type in draft note, wait for Draft saved, abort.
    Start-Yard $feature.tour 'drafts'
    Trace 'documents-tour-init'
    Read-Card initial @('Documents')
    Read-Card 'launch-a-ready' @('Edit the note to save a draft.') -Phrase
    $note = Wait-TourElement 'Draft note editor' @{ Name = 'Draft note'; IsKeyboardFocusable = $true; IsOffscreen = $false }
    $note.SetFocus()
    [void](Wait-Observation 'focus on Draft note' {
        $focused = [System.Windows.Automation.AutomationElement]::FocusedElement
        $focused -and [System.Windows.Automation.Automation]::Compare($focused, $note)
    })
    [Windows.Forms.SendKeys]::SendWait('^a')
    [Windows.Forms.SendKeys]::SendWait($sentinel)
    Read-Card 'launch-a-saved' @('Draft saved') -Phrase
    Wait-DocDraftsPhase 'after-a' $homeDir $sentinel
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/lifecycle.jsonl') -Destination (Join-Path $caseDir 'launch-a-lifecycle.jsonl') -Force
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/yard.log') -Destination (Join-Path $caseDir 'launch-a-yard.log') -Force
    Click-Yard 'Abort the app'
    if (-not $script:app.WaitForExit(15000)) { throw 'Launch A did not abort in time.' }
    $abortCode = $script:app.ExitCode
    $script:app.Dispose()
    $script:app = $null
    if ($abortCode -eq 0) { throw 'Expected non-zero exit code after Abort the app.' }
    Driver-Log "Launch A aborted with exit code $abortCode."

    # Launch B: same home; Restore, Discard, and typed text must appear; press Discard.
    Start-Yard $feature.tour 'drafts'
    Trace 'documents-tour-init'
    Read-Card 'launch-b-initial' @('Documents')
    [void](Wait-TourElement 'Restore button' @{ Name = 'Restore'; ControlType = [System.Windows.Automation.ControlType]::Button; IsOffscreen = $false })
    [void](Wait-TourElement 'Discard button' @{ Name = 'Discard'; ControlType = [System.Windows.Automation.ControlType]::Button; IsOffscreen = $false })
    Read-Card 'launch-b-text' @($sentinel) -Phrase
    Wait-DocDraftsPhase 'after-b-start' $homeDir $sentinel
    Capture 'launch-b-offered'
    Click-Yard 'Discard'
    Wait-DocDraftsPhase 'after-b-discard' $homeDir $sentinel
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/lifecycle.jsonl') -Destination (Join-Path $caseDir 'launch-b-lifecycle.jsonl') -Force
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/yard.log') -Destination (Join-Path $caseDir 'launch-b-yard.log') -Force
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'Launch B did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null

    # Launch C: same home; nothing is offered.
    Start-Yard $feature.tour 'drafts'
    Trace 'documents-tour-init'
    Read-Card 'launch-c-initial' @('Documents')
    Read-Card 'launch-c-ready' @('Edit the note to save a draft.') -Phrase
    $restore = Find-Element $script:yardWindow @{ Name = 'Restore'; ControlType = [System.Windows.Automation.ControlType]::Button; IsOffscreen = $false }
    $discard = Find-Element $script:yardWindow @{ Name = 'Discard'; ControlType = [System.Windows.Automation.ControlType]::Button; IsOffscreen = $false }
    if ($restore -or $discard) { throw 'Draft Restore/Discard controls were still offered on launch C.' }
    Wait-DocDraftsPhase 'after-c' $homeDir $sentinel
    Capture final
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/lifecycle.jsonl') -Destination (Join-Path $caseDir 'launch-c-lifecycle.jsonl') -Force
    Copy-Item -LiteralPath (Join-Path $homeDir 'logs/yard.log') -Destination (Join-Path $caseDir 'launch-c-yard.log') -Force
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^q')
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw 'Launch C did not quit cleanly with exit code 0.'
    }
    $script:app.Dispose()
    $script:app = $null
}

function Run-FeatureCase([string]$Name) {
    switch ($Name) {
        'documents-watch-folder' { [void](Run-Case $Name { Run-DocumentsWatchFolder $Name }) }
        'documents-drafts' { [void](Run-Case $Name { Run-DocumentsDrafts $Name }) }
        default {
            [void](Run-Case $Name {
                Start-Yard $feature.tour (Get-TourSpec $Name value)
                Trace (Get-TourSpec $Name init)
                Read-Card initial @((Get-TourSpec $Name title))
                $index = 0
                $after = 0
                foreach ($line in @(Get-TourSpec $Name steps)) {
                    $kind, $value = $line -split "`t", 2
                    if ($kind -in @('click','select','combobox','focus','key','type','pointer','content_click')) {
                        $after = @(Get-Content (Join-Path $caseDir home/logs/lifecycle.jsonl)).Count
                    }
                    switch ($kind) {
                        click { Click-Yard $value }
                        screen { Read-Card "step-$index" @($value) -Phrase }
                        trace {
                            $manifest = Join-Path $PSScriptRoot 'feature.json'
                            & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') $manifest $Name check --home (Join-Path $caseDir home) --step $index --after $after
                            if ($LASTEXITCODE -ne 0) { throw 'Missing operation trace result' }
                        }
                        default { throw 'Unknown tour step' }
                    }
                    $index++
                }
                Capture final
                $manifest = Join-Path $PSScriptRoot 'feature.json'
                & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') $manifest $Name privacy --home (Join-Path $caseDir home)
                if ($LASTEXITCODE -ne 0) { throw 'Feature privacy or ERROR check failed' }
            })
        }
    }
}
