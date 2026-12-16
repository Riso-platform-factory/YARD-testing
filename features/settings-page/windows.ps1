. (Join-Path $PSScriptRoot common.ps1)

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $env:SETTINGS_EDITOR_TOUR = '1'
        try {
            Start-Yard $feature.tour 1
            Trace a11y-tour-init
            Trace settings-editor-tour
            Read-Card previous @('Accessibility')
            $field = Wait-TourElement 'previous Name input' @{ Name = 'Name'; ControlType = [System.Windows.Automation.ControlType]::Edit }
            $field.SetFocus()
            [Windows.Forms.SendKeys]::SendWait('^,')
            Trace settings-editor-open --message opened
            Trace page-open --field page=settings_editor.settings
            Assert-SettingsPage
            Read-Card page @('Search settings')
            switch ($Name) {
                settings-page-search {
                    [Windows.Forms.SendKeys]::SendWait('page_size')
                    Assert-SettingsPage filtered 'Search settings' page_size
                    Capture filtered
                    [Windows.Forms.SendKeys]::SendWait('^azzzyardsettingsnomatchzzz')
                    Assert-SettingsPage empty 'Search settings' zzzyardsettingsnomatchzzz
                    Read-Card empty @('No settings match')
                }
                settings-page-escape {
                    [Windows.Forms.SendKeys]::SendWait('{ESC}')
                    Trace page-close --field page=settings_editor.settings
                    Assert-SettingsPage closed
                    Read-Card returned @('Accessibility')
                }
            }
            Capture final
            & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') (Join-Path $PSScriptRoot feature.json) $Name privacy --home (Join-Path $caseDir home)
            if ($LASTEXITCODE -ne 0) { throw 'Settings privacy check failed' }
        } finally { Remove-Item Env:SETTINGS_EDITOR_TOUR -ErrorAction SilentlyContinue }
    })
}
