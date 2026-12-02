$settingsChecks = Join-Path $PSScriptRoot checks.py

function Test-SettingsFile([string]$Operation) {
    $ErrorActionPreference = 'Continue'
    $output = & python $settingsChecks $Operation (Join-Path $caseDir home) @args 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Send-SettingsKey([string]$Keys) {
    [System.Windows.Forms.SendKeys]::SendWait($Keys)
    [System.Windows.Forms.Application]::DoEvents()
}

function Find-SettingsControl([string]$Label) {
    Wait-Observation "settings control '$Label'" {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        Find-YardButton $script:yardWindow $Label -AnyControlType
    }
}

function Click-SettingsControl([string]$Label) {
    if ($Label -eq 'Settings editor tour') {
        Focus-Window $script:yardHandle
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $control = Find-YardButton $script:yardWindow $Label -AnyControlType
        if (-not $control) {
            try { Write-UiaTree $script:yardWindow 'settings-section-uia.csv' -Raw }
            catch { Driver-Log "Could not capture the raw UIA tree for the settings section. $_" }
            Click-YardVisibleLabel $Label 'settings-section'
            return
        }
    } else { $control = Find-SettingsControl $Label }
    Click-Element $control
    Driver-Log "Clicked UI Automation control '$Label'"
}

function Get-SettingsFocus {
    $element = [System.Windows.Automation.AutomationElement]::FocusedElement
    if (-not $element) {
        return [pscustomobject]@{ Name = $null; ControlType = $null; RuntimeId = $null; InsideYard = $false }
    }
    $current = $element.Current
    $runtimeId = $element.GetRuntimeId() -join '.'
    $insideYard = $false
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    for ($node = $element; $node; $node = $walker.GetParent($node)) {
        if ($node.Current.NativeWindowHandle -eq $script:yardHandle.ToInt64()) {
            $insideYard = $true
            break
        }
    }
    [pscustomobject]@{
        Name = $current.Name
        ControlType = $current.ControlType.ProgrammaticName
        RuntimeId = $runtimeId
        InsideYard = $insideYard
    }
}

function Set-SettingsInput([string]$Label, [string]$Value, [switch]$Blur) {
    Click-SettingsControl $Label
    Send-SettingsKey '^a{BACKSPACE}'
    if ($Value) { Send-SettingsKey $Value }
    if (-not $Blur) { Send-SettingsKey '{ENTER}' }
}

function Trace-SettingsChange([string]$Field, [string]$Section = 'settings_editor_tour') {
    Trace settings-editor-change --field "section=$Section" --field "field=$Field"
    Trace settings-write --field "section=$Section" --field "field=$Field" --message written
}

function Run-SettingsCase([string]$Name) {
    switch ($Name) {
        { $_ -in 'settings-invalid-number', 'settings-reset' } { Test-SettingsFile seed page }
        settings-completion { Test-SettingsFile seed schema }
        settings-builtins { Test-SettingsFile seed theme }
    }
    Start-Yard $feature.tour 1
    Trace settings-describe --field section=settings_editor_tour --message described
    Trace settings-schema-write --message written
    if ($Name -eq 'settings-schema') {
        Test-SettingsFile schema
        return
    }

    Send-SettingsKey '^,'
    Trace settings-editor-open --message opened
    if ($Name -ne 'settings-builtins') { Click-SettingsControl 'Settings editor tour' }
    switch ($Name) {
        settings-open { Read-Card editor @('Settings', 'Preview', 'Page size') }
        settings-edit {
            Click-SettingsControl Preview
            Click-SettingsControl Sort
            Click-SettingsControl date
            Set-SettingsInput 'Page size' 25
            Set-SettingsInput Greeting 'Runner-fixture-greeting' -Blur
            Click-SettingsControl 'Page size'
            foreach ($field in 'preview', 'sort', 'page_size', 'greeting') { Trace-SettingsChange $field }
            Test-SettingsFile edits
            foreach ($label in 'Preview', 'Sort', 'Page size', 'Greeting') {
                $null = Find-SettingsControl "Reset $label"
            }
            Read-Card modified @('Preview Modified Reset', 'Sort Modified Reset', 'Page size Modified Reset', 'Greeting Modified Reset') -Phrase
        }
        settings-sort-keys {
            Click-SettingsControl Sort
            $null = Find-SettingsControl date
            Start-Sleep -Milliseconds 200
            Send-SettingsKey '{DOWN}{ENTER}'
            Trace-SettingsChange sort
            Test-SettingsFile sort
            $null = Wait-Observation 'Sort options close after Enter' {
                -not (Find-YardButton $script:yardWindow name -AnyControlType)
            }
            Read-Card sort-saved @('date') -Phrase
            $before = Wait-Observation 'stable focus before opening Sort' { Get-SettingsFocus }
            Driver-Log "UI Automation focus before Sort opened: $($before | ConvertTo-Json -Compress)."
            if (-not $before.InsideYard -or -not $before.RuntimeId) { throw 'No identifiable focus inside YARD before opening Sort.' }
            Click-SettingsControl Sort
            $null = Find-SettingsControl name
            Start-Sleep -Milliseconds 200
            Send-SettingsKey '{ESC}'
            try {
                $null = Wait-Observation 'focus restored and Sort options gone after Escape' {
                    $after = Get-SettingsFocus
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    $after.InsideYard -and $after.RuntimeId -ceq $before.RuntimeId -and
                        -not (Find-YardButton $script:yardWindow name -AnyControlType)
                }
            } catch {
                $failure = $_
                try {
                    $after = Get-SettingsFocus
                    Driver-Log "UI Automation focus after Escape timeout: $($after | ConvertTo-Json -Compress)."
                } catch { Driver-Log "Could not query UI Automation focus after Escape timeout. $_" }
                throw $failure
            }
            Driver-Log "UI Automation restored focus to RuntimeId $($before.RuntimeId)."
            Read-Card sort-closed @('Settings', 'date') -Phrase
            Test-SettingsFile sort
        }
        settings-invalid-number {
            Set-SettingsInput 'Page size' 0
            Trace settings-editor-change --field section=settings_editor_tour --field field=page_size --level INFO --message refused
            Read-Card refused @('Enter a number of at least 1.') -Phrase
            Test-SettingsFile page
        }
        settings-reset {
            Click-SettingsControl 'Reset Page size'
            Trace settings-reset --field section=settings_editor_tour --field field=page_size --message reset
            Test-SettingsFile reset
            Read-Card reset @('10')
        }
        settings-file-reload {
            if (Test-Path (Join-Path $env:YARD_HOME 'config/settings.json')) { throw 'Expected a fresh configuration.' }
            Click-SettingsControl 'Edit Advanced in settings.json'
            Trace external-open --field kind=open --message 'handed off'
            Test-SettingsFile reload
            Focus-Window $script:yardHandle
            Trace settings-reload --message changed --event-field section=settings_editor_tour
            Read-Card reloaded @('Runner-fixture-reloaded', 'Advanced Modified Reset') -Phrase
            $null = Find-SettingsControl 'Reset Advanced'
            throw [DesktopInputUnavailableException]::new('The hand-off and reload were verified. The runner has no configured desktop JSON editor to verify the associated app opens.')
        }
        settings-completion {
            Test-SettingsFile schema
            Click-SettingsControl Preview
            Trace-SettingsChange preview
            Test-SettingsFile schema-link
            throw [DesktopInputUnavailableException]::new('The schema and its preserved reference were verified. This runner does not drive VS Code completion.')
        }
        settings-builtins {
            Click-SettingsControl Theme
            Click-SettingsControl Mode
            Click-SettingsControl light
            Trace-SettingsChange mode theme
            Trace theme-apply --field mode=light --message applied
            Test-SettingsFile mode
            Read-Card theme-mode @('light')
            Set-SettingsInput 'Ui font size' 18
            Trace-SettingsChange ui_font_size theme
            Test-SettingsFile font
            Set-SettingsInput 'Ui font size' ''
            Trace settings-reset --field section=theme --field field=ui_font_size --message reset
            Test-SettingsFile mode
            Click-SettingsControl 'Ui density'
            Click-SettingsControl compact
            Trace-SettingsChange ui_density theme
            Test-SettingsFile density
            Click-SettingsControl 'Ui density'
            Click-SettingsControl 'Use default'
            Trace settings-reset --field section=theme --field field=ui_density --message reset
            Test-SettingsFile mode
            Click-SettingsControl Network
            Read-Card network @('Proxy')
            $proxy = Find-SettingsControl Proxy
            if ($proxy.Current.ControlType -ne [System.Windows.Automation.ControlType]::Edit) {
                throw 'UI Automation did not expose Proxy as a text input.'
            }
        }
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-SettingsCase $Name })
}
