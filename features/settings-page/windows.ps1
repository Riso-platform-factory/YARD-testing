. (Join-Path $PSScriptRoot common.ps1)

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Start-Yard $feature.tour 1
        Trace a11y-tour-init
        Read-Card previous @('Accessibility')
        $field = Wait-TourElement 'previous Name input' @{ Name = 'Name'; ControlType = [System.Windows.Automation.ControlType]::Edit }
        $field.SetFocus()
        [Windows.Forms.SendKeys]::SendWait('^,')
        Trace settings-editor-open --message opened
        Trace page-open --field page=settings_editor.settings
        Assert-SettingsPage
        Capture page $script:yardWindow
        $search = Wait-TourElement 'focused empty Settings search' @{ Name = 'Search settings'; ControlType = [System.Windows.Automation.ControlType]::Edit }
        if ($search.Current.HelpText -cne 'Search settings') { throw 'Settings search placeholder is missing from UIA HelpText.' }
        $field = $search.Current.BoundingRectangle
        $window = $script:yardWindow.Current.BoundingRectangle
        $windowPixels = [Drawing.Rectangle]::FromLTRB([int]$window.Left, [int]$window.Top, [int]$window.Right, [int]$window.Bottom)
        $origin = ([Drawing.Rectangle]::Intersect([Windows.Forms.SystemInformation]::VirtualScreen, $windowPixels)).Location
        if ($field.IsEmpty -or $search.Current.IsOffscreen) { throw 'Settings search has no visible native bounds.' }
        $region = [Drawing.Rectangle]::new([int]($field.X - $origin.X), [int]($field.Y - $origin.Y), [int]$field.Width, [int]$field.Height)
        Read-Card page-search @('Search settings') -Region $region -FocusedPlaceholder
        switch ($Name) {
            settings-page-search {
                [Windows.Forms.SendKeys]::SendWait('language.locale')
                Assert-SettingsPage filtered 'Search settings' language.locale
                Capture filtered
                [Windows.Forms.SendKeys]::SendWait('^azzzyardsettingsnomatchzzz')
                Assert-SettingsPage empty 'Search settings' zzzyardsettingsnomatchzzz
                Read-Card empty @('No settings match') -Phrase
            }
            settings-page-escape {
                [Windows.Forms.SendKeys]::SendWait('{ESC}')
                Assert-SettingsPage
                [Windows.Forms.SendKeys]::SendWait('^w')
                Trace page-close --field page=settings_editor.settings
                Assert-SettingsPage closed
                Read-Card returned @('Accessibility')
            }
        }
        Capture final
        & python (Join-Path $PSScriptRoot '../../scripts/tour-case.py') (Join-Path $PSScriptRoot feature.json) $Name privacy --home (Join-Path $caseDir home)
        if ($LASTEXITCODE -ne 0) { throw 'Settings privacy check failed' }
    })
}
