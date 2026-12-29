# Includes settings-page/common.ps1 and the raw UIA FullDescription reader.
. (Join-Path $PSScriptRoot '../managed-config/windows.ps1')
$brokenChecks = Join-Path $PSScriptRoot checks.py

function Test-BrokenFile([string]$Operation, [string]$Phase) {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $brokenChecks $Operation (Join-Path $caseDir home) $Phase 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Assert-BrokenView([string]$Phase, [string]$Image = $Phase) {
    $path = Join-Path $caseDir "$Image-uia.json"
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Settings $Phase" {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            if ($Phase -like 'page-*') {
                # AccessKit puts the callout body in FullDescription, not HelpText.
                $nodes = Read-ManagedNode $script:yardWindow
            } else {
                $nodes = @(Get-RawUiaDescendants $script:yardWindow | ForEach-Object {
                    $current = $_.Current
                    $text = ''
                    if ($current.ControlType -eq [System.Windows.Automation.ControlType]::Text) {
                        $pattern = Get-Pattern $_ ([System.Windows.Automation.TextPattern]::Pattern)
                        if ($pattern) { $text = $pattern.DocumentRange.GetText(-1).Trim() }
                        else {
                            $pattern = Get-Pattern $_ ([System.Windows.Automation.ValuePattern]::Pattern)
                            if ($pattern) { $text = $pattern.Current.Value }
                        }
                    }
                    [pscustomobject]@{ name = $current.Name; role = $current.ControlType.ProgrammaticName; text = $text }
                })
            }
            ConvertTo-Json -InputObject $nodes -Depth 100 | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $brokenChecks view $path $Phase 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = $output -join ' '
            return $false
        } 6)
    } catch {
        throw "$($_.Exception.Message) $($state.error)"
    }
    Capture $Image $script:yardWindow
}

function Get-BrokenButton([string]$Label) {
    Wait-Observation "Settings button '$Label'" {
        Find-SettingsElementOnce $Label ([System.Windows.Automation.ControlType]::Button) -IncludeOffscreen
    }
}

function Click-BrokenButton([string]$Label) {
    $button = Get-BrokenButton $Label
    Click-SettingsElement $button $Label ([System.Windows.Automation.ControlType]::Button)
}

function Open-BrokenSettings([string]$Origin) {
    [Windows.Forms.SendKeys]::SendWait('^,')
    Trace settings-editor-open --message opened
    Trace page-open --field page=settings_editor.settings
    Assert-BrokenView "page-$Origin"
}

function Show-BrokenConfirmation([string]$Image) {
    Click-BrokenButton 'Reset file'
    Assert-BrokenView confirm $Image
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Test-BrokenFile seed $Name
        $previous = $env:YARD_LIFECYCLE
        try {
            $env:YARD_LIFECYCLE = $feature.case_lifecycle
            Start-Yard $feature.tour $feature.runner.$Name.value
        } finally {
            $env:YARD_LIFECYCLE = $previous
        }
        Trace settings-tour --field case=broken
        if ($Name -eq 'broken-runtime') {
            Trace settings-load --message 'no settings file'
            if (Test-Path (Join-Path $env:YARD_HOME config/settings.json)) { throw 'Unexpected initial settings file' }
            Invoke-Element (Get-BrokenButton 'Break settings.json')
            Assert-BrokenView toast-runtime
            Trace settings-tour-break --message 'broken fixture written'
            Trace settings-reload --level WARN --message 'the settings file cannot be read'
            Trace toast-show --field kind=warning
            Invoke-Element (Get-BrokenButton Dismiss)
            Open-BrokenSettings runtime
            Test-BrokenFile disk runtime
        } else {
            Trace settings-load --level WARN --message 'the settings file cannot be read'
            if ($Name -eq 'broken-startup') {
                Assert-BrokenView toast-startup
                Trace toast-show --field kind=warning
                Invoke-Element (Get-BrokenButton Dismiss)
            }
            Open-BrokenSettings startup
        }

        switch ($Name) {
            broken-startup { Test-BrokenFile disk startup }
            broken-refused-change {
                Click-BrokenButton 'Automatic updates'
                Trace settings-editor-change --field section=updates --field field=automatic --level INFO --message refused
                Assert-BrokenView change
                Test-BrokenFile disk change
            }
            broken-reset {
                Show-BrokenConfirmation before-cancel
                Click-BrokenButton Cancel
                Assert-BrokenView cancel
                Test-BrokenFile disk cancel
                Show-BrokenConfirmation first-confirm
                Click-BrokenButton 'Confirm reset'
                Assert-BrokenView reset
                Test-BrokenFile disk reset
                Invoke-Element (Get-BrokenButton Dismiss)
                [Windows.Forms.SendKeys]::SendWait('^w')
                Trace page-close --field page=settings_editor.settings
                Invoke-Element (Get-BrokenButton 'Break settings.json')
                Trace settings-tour-break --message 'broken fixture written'
                Trace settings-reload --level WARN --message 'the settings file cannot be read'
                Open-BrokenSettings runtime
                Show-BrokenConfirmation second-confirm
                Click-BrokenButton 'Confirm reset'
                Assert-BrokenView again
                Test-BrokenFile disk again
            }
            broken-reset-unchanged {
                Show-BrokenConfirmation confirm
                $button = Get-BrokenButton 'Confirm reset'
                $target = Assert-PointerTargetVisible $button $script:yardHandle 'Confirm reset'
                $config = Join-Path $env:YARD_HOME config
                # Resolve the click first so the watcher cannot consume a whole UIA lookup interval.
                [IO.File]::Replace((Join-Path $config settings.valid), (Join-Path $config settings.json), [NullString]::Value)
                [DesktopInput]::Click($target.X, $target.Y)
                Assert-BrokenView unchanged
                Test-BrokenFile disk unchanged
            }
        }
        & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') (Join-Path $PSScriptRoot feature.json) $Name privacy --home $env:YARD_HOME
        if ($LASTEXITCODE -ne 0) { throw 'Broken file privacy check failed' }
    })
}
