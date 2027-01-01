. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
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

function Find-SettingsControl([string]$Label, $ControlType = $null, [switch]$IncludeOffscreen) {
    Wait-Observation "settings control '$Label'" {
        Find-SettingsElementOnce $Label $ControlType -IncludeOffscreen:$IncludeOffscreen
    }
}

function Click-SettingsControl([string]$Label, $ControlType = $null) {
    $includeOffscreen = ($ControlType -ne [System.Windows.Automation.ControlType]::CheckBox)
    if ($Label -eq 'Settings editor tour') {
        Focus-Window $script:yardHandle
        $targetType = if ($ControlType) { $ControlType } else { [System.Windows.Automation.ControlType]::ListItem }
        $control = Find-SettingsElementOnce $Label $targetType -IncludeOffscreen
        if (-not $control) {
            try { Write-UiaTree $script:yardWindow 'settings-section-uia.csv' -Raw }
            catch { Driver-Log "Could not capture the raw UIA tree for the settings section. $_" }
            Click-YardVisibleLabel $Label 'settings-section'
            return
        }
        Click-SettingsElement $control $Label $targetType
    } else {
        $control = Find-SettingsControl $Label $ControlType -IncludeOffscreen:$includeOffscreen
        Click-SettingsElement $control $Label $ControlType
    }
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

function Set-SettingsInput([string]$Label, [string]$Value, [switch]$Blur, [switch]$RequireFocus) {
    Click-SettingsControl $Label ([System.Windows.Automation.ControlType]::Edit)
    if ($RequireFocus) {
        $state = @{ focus = $null }
        try {
            $null = Wait-Observation "focus on in-YARD Edit '$Label'" {
                $state.focus = Get-SettingsFocus
                $state.focus.InsideYard -and $state.focus.ControlType -ceq 'ControlType.Edit' -and $state.focus.Name -ceq $Label
            }
        } catch {
            $observed = if ($state.focus) { $state.focus | ConvertTo-Json -Compress } else { 'none' }
            throw "Expected keyboard focus on in-YARD Edit '$Label' before sending keys; observed $observed. $($_.Exception.Message)"
        }
        Driver-Log "UI Automation focus on '$Label': $($state.focus | ConvertTo-Json -Compress)."
    }
    Send-SettingsKey '^a{BACKSPACE}'
    if ($Value) { Send-SettingsKey $Value }
    if (-not $Blur) { Send-SettingsKey '{ENTER}' }
}

function Trace-SettingsChange([string]$Field, [string]$Section = 'settings_editor_tour') {
    Trace settings-editor-change --field "section=$Section" --field "field=$Field"
    Trace settings-write --field "section=$Section" --field "field=$Field" --message written
}

function Invoke-ThemePreviewAction([string]$Step) {
    $combo = [System.Windows.Automation.ControlType]::ComboBox
    $choice = [System.Windows.Automation.ControlType]::CheckBox
    switch ($Step) {
        '01-appearance' {
            Test-SettingsFile preview-seed
            Start-Yard $feature.tour 1
            Send-SettingsKey '^,'
            Assert-SettingsPage
            Click-SettingsControl Appearance ([System.Windows.Automation.ControlType]::ListItem)
            $null = Find-SettingsControl Light $combo
        }
        { $_ -in '02-light-open', '05-light-reopen' } {
            Click-SettingsControl Light $combo
            $null = Find-SettingsControl 'AAA Preview Light B' $choice
        }
        { $_ -in '03-light-highlight', '06-light-highlight', '09-dark-highlight' } {
            Send-SettingsKey '{DOWN}'
            Driver-Log 'Sent Down to the open theme list.'
        }
        { $_ -in '04-light-escape', '10-dark-escape' } {
            Send-SettingsKey '{ESC}'
            $null = Wait-Observation 'theme list closes after Escape' {
                -not (Find-SettingsElementOnce 'AAA Preview Light B' $choice) -and
                -not (Find-SettingsElementOnce 'AAA Preview Dark B' $choice)
            }
        }
        '07-light-enter' {
            Send-SettingsKey '{ENTER}'
            $null = Wait-Observation 'Light list closes after Enter' {
                -not (Find-SettingsElementOnce 'AAA Preview Light A' $choice)
            }
        }
        '08-dark-open' {
            Click-SettingsControl Dark $combo
            $null = Find-SettingsControl 'AAA Preview Dark B' $choice
        }
    }
}

function Run-ThemePreview {
    $steps = @('01-appearance', '02-light-open', '03-light-highlight', '04-light-escape',
        '05-light-reopen', '06-light-highlight', '07-light-enter',
        '08-dark-open', '09-dark-highlight', '10-dark-escape')
    $blocked = ''
    $failure = ''
    foreach ($step in $steps) {
        if (-not $blocked) {
            try { Invoke-ThemePreviewAction $step }
            catch { $blocked = "Cannot drive ${step}: $($_.Exception.Message)" }
        }
        if ($blocked) {
            try { Capture $step $script:yardWindow } catch { Driver-Log "Screenshot unavailable for ${step}: $_" }
            Driver-Log "BLOCKED ${step}: $blocked. This screenshot shows the stopped desktop."
            continue
        }
        Start-Sleep -Milliseconds 300
        $state = @{ detail = '' }
        try {
            $null = Wait-Observation "theme preview observation $step" {
                try { Capture $step $script:yardWindow }
                catch { throw [DesktopInputUnavailableException]::new("Screenshot unavailable for ${step}: $_") }
                $ErrorActionPreference = 'Continue'
                $output = & python $settingsChecks preview (Join-Path $caseDir home) $step (Join-Path $caseDir "$step.png") 2>&1
                $state.detail = $output -join ' '
                if ($LASTEXITCODE -eq 0) { return $true }
                return $false
            }
        } catch [DesktopInputUnavailableException] {
            $blocked = $_.Exception.Message
            Driver-Log "BLOCKED ${step}: $blocked"
            continue
        } catch {
            Driver-Log "FAIL ${step}: $($state.detail)"
            $failure = "Theme preview ${step}: $($state.detail)"
            $blocked = "Not attempted after failed observation at $step"
            continue
        }
        Driver-Log $state.detail
    }
    if ($failure) { throw $failure }
    if ($blocked) { throw [DesktopInputUnavailableException]::new($blocked) }
}

function Run-SettingsCase([string]$Name) {
    if ($Name -eq 'settings-theme-preview') { Run-ThemePreview; return }
    switch ($Name) {
        { $_ -in 'settings-invalid-number', 'settings-reset' } { Test-SettingsFile seed page }
        settings-completion { Test-SettingsFile seed schema }
        settings-builtins { Test-SettingsFile seed theme }
    }
    Start-Yard $feature.tour 1
    Trace settings-describe --field section=settings_editor_tour
    Trace settings-schema-write --message written
    if ($Name -eq 'settings-schema') {
        Test-SettingsFile schema
        return
    }

    Send-SettingsKey '^,'
    Trace settings-editor-open --message opened
    Assert-SettingsPage
    $listItem = [System.Windows.Automation.ControlType]::ListItem
    $comboBox = [System.Windows.Automation.ControlType]::ComboBox
    $checkBox = [System.Windows.Automation.ControlType]::CheckBox
    $btnType = [System.Windows.Automation.ControlType]::Button
    $editBox = [System.Windows.Automation.ControlType]::Edit
    if ($Name -ne 'settings-builtins') { Click-SettingsControl 'Settings editor tour' $listItem }
    switch ($Name) {
        settings-open { Read-Card editor @('Settings', 'Preview', 'Page size') -Phrase }
        settings-edit {
            Click-SettingsControl Preview $btnType
            Click-SettingsControl Sort $comboBox
            Click-SettingsControl date $checkBox
            $null = Wait-Observation 'Sort options close after choosing date' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                -not (Find-YardButton $script:yardWindow name -AnyControlType)
            }
            Set-SettingsInput 'Page size' 25 -RequireFocus
            Trace-SettingsChange page_size
            Set-SettingsInput Greeting 'Runner-fixture-greeting' -Blur
            Click-SettingsControl 'Page size' $editBox
            foreach ($field in 'preview', 'sort', 'greeting') { Trace-SettingsChange $field }
            Test-SettingsFile edits
            foreach ($label in 'Preview', 'Sort', 'Page size', 'Greeting') {
                $null = Find-SettingsControl "Reset $label" $btnType
            }
            Read-Card modified @('Preview Modified Reset', 'Sort Modified Reset', 'Page size Modified Reset', 'Greeting Modified Reset') -Phrase
        }
        settings-sort-keys {
            Click-SettingsControl Sort $comboBox
            $null = Find-SettingsControl date $checkBox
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
            Click-SettingsControl Sort $comboBox
            $null = Find-SettingsControl name $checkBox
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
            Click-SettingsControl 'Reset Page size' $btnType
            Trace settings-reset --field section=settings_editor_tour --field field=page_size --message reset
            Test-SettingsFile reset
            $toastMessage = 'Page size reset to default'
            $statusType = [System.Windows.Automation.ControlType]::StatusBar
            $toast = $null
            try {
                $toast = Wait-Observation "reset toast '$toastMessage'" {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    $found = Find-Element $script:yardWindow @{ Name = $toastMessage; ControlType = $statusType; IsOffscreen = $false }
                    if ($found) { return $found }
                    $found = Get-RawUiaDescendants $script:yardWindow | Where-Object {
                        try { $_.Current.Name -ceq $toastMessage -and -not $_.Current.IsOffscreen }
                        catch [System.Windows.Automation.ElementNotAvailableException] { $false }
                    } | Select-Object -First 1
                    if ($found) { return $found }
                    Get-RawUiaDescendants $script:yardWindow | Where-Object {
                        try { $_.Current.ControlType -eq $statusType -and -not $_.Current.IsOffscreen -and -not $_.Current.BoundingRectangle.IsEmpty }
                        catch [System.Windows.Automation.ElementNotAvailableException] { $false }
                    } | Select-Object -First 1
                } 4
            } catch {
                Driver-Log "UIA did not expose a status toast before OCR: $($_.Exception.Message)"
            }
            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            if ($scale -le 0) { $scale = 1.0 }
            $toastRegion = if ($toast) { Get-WindowRelativeRegion $toast ([int][Math]::Ceiling(12 * $scale)) } else { [Drawing.Rectangle]::Empty }
            if (-not $toastRegion.IsEmpty) {
                $toastRole = ''
                $toastName = ''
                try {
                    $toastRole = $toast.Current.ControlType.ProgrammaticName
                    $toastName = $toast.Current.Name
                } catch [System.Windows.Automation.ElementNotAvailableException] {}
                Driver-Log "Located reset toast via UIA ($toastRole '$toastName'); cropping region $($toastRegion.X),$($toastRegion.Y) $($toastRegion.Width)x$($toastRegion.Height)."
                Capture reset $script:yardWindow
                Read-Card reset-toast @($toastMessage) -Phrase -Region $toastRegion
            } else {
                Read-Card reset @($toastMessage) -Phrase
            }
            $observed = @{ value = $null }
            try {
                [void](Wait-Observation "Page size UIA ValuePattern == '10'" {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    $edit = Find-Element $script:yardWindow @{ Name = 'Page size'; ControlType = $editBox; IsOffscreen = $false }
                    if (-not $edit) {
                        $edit = Get-RawUiaDescendants $script:yardWindow | Where-Object {
                            $_.Current.Name -ceq 'Page size' -and $_.Current.ControlType -eq $editBox -and -not $_.Current.IsOffscreen
                        } | Select-Object -First 1
                    }
                    if (-not $edit) { return $false }
                    $pattern = Get-Pattern $edit ([System.Windows.Automation.ValuePattern]::Pattern)
                    if (-not $pattern) { return $false }
                    $observed.value = $pattern.Current.Value
                    $observed.value -ceq '10'
                })
            } catch {
                throw "Expected Page size UIA ValuePattern '10', observed '$($observed.value)'. $($_.Exception.Message)"
            }
            Driver-Log "Verified UIA ValuePattern 'Page size' == '10'."
        }
        settings-file-reload {
            if (Test-Path (Join-Path $env:YARD_HOME 'config/settings.json')) { throw 'Expected a fresh configuration.' }
            Test-SettingsFile reload
            Focus-Window $script:yardHandle
            Trace settings-reload --message changed --event-field section=settings_editor_tour
            Read-Card reloaded @('Runner-fixture-reloaded', 'Advanced Modified Reset') -Phrase
            $null = Find-SettingsControl 'Reset Advanced' $btnType
            $null = Find-SettingsControl Flag $btnType
        }
        settings-completion {
            Test-SettingsFile schema
            Click-SettingsControl Preview $btnType
            Trace-SettingsChange preview
            Test-SettingsFile schema-link
            throw [DesktopInputUnavailableException]::new('The schema and its preserved reference were verified. This runner does not drive VS Code completion.')
        }
        settings-builtins {
            Click-SettingsControl Appearance $listItem
            Click-SettingsControl Mode $comboBox
            Click-SettingsControl Light $checkBox
            Trace-SettingsChange mode theme
            Trace theme-apply --field mode=light --message applied
            Test-SettingsFile mode
            Read-Card theme-mode @('Light') -Phrase
            Set-SettingsInput 'Ui font size' 18
            Trace-SettingsChange ui_font_size theme
            Test-SettingsFile font
            Set-SettingsInput 'Ui font size' ''
            Trace settings-reset --field section=theme --field field=ui_font_size --message reset
            Test-SettingsFile mode
            Click-SettingsControl 'Ui density' $comboBox
            Click-SettingsControl compact $checkBox
            Trace-SettingsChange ui_density theme
            Test-SettingsFile density
            Click-SettingsControl 'Ui density' $comboBox
            Click-SettingsControl 'Use default' $checkBox
            Trace settings-reset --field section=theme --field field=ui_density --message reset
            Test-SettingsFile mode
            Click-SettingsControl Network $listItem
            Read-Card network @('Proxy') -Phrase
            $proxy = Find-SettingsControl Proxy $editBox
            if ($proxy.Current.ControlType -ne [System.Windows.Automation.ControlType]::Edit) {
                throw 'UI Automation did not expose Proxy as a text input.'
            }
        }
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-SettingsCase $Name })
}
