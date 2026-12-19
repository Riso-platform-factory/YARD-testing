$pageTabsChecks = Join-Path $PSScriptRoot checks.py
function Invoke-PageTabsCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $pageTabsChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code -ne 0) {
        $detail = (($output | ForEach-Object { "$_" }) | Select-Object -Last 6) -join ' '
        throw "Page tabs evidence check failed: $detail"
    }
}
function Read-PageTabsNode($Element, $Parent, $Rows) {
    $id = $Rows.Count
    $c = $Element.Current
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $Rows.Add([pscustomobject]@{ id=$id; parent=$Parent; name=$c.Name
        role=$c.ControlType.ProgrammaticName; focused=$c.HasKeyboardFocus
        value=$(if ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' })
        selected=$(if ($selected) { $selected.Current.IsSelected } else { $false }) })
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-PageTabsNode $child $id $Rows
        $child = $walker.GetNextSibling($child)
    }
}
function Assert-PageTabs([string]$Phase, [string]$Locale='en') {
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Page tabs $Phase $Locale" {
            $window = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = [System.Collections.Generic.List[object]]::new()
            Read-PageTabsNode $window $null $rows
            $path = Join-Path $caseDir "$Locale-$Phase-uia.json"
            ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $pageTabsChecks tree $path $Phase $Locale 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
}
function Set-PageTabsLocale([string]$Locale) {
    & python (Join-Path $PSScriptRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw 'Locale fixture failed' }
}
function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Set-PageTabsLocale en
        try {
            Start-Yard $feature.tour 1
            Trace a11y-tour-init
            Assert-PageTabs root
            $field = Wait-TourElement 'root Name input' @{Name='Name'; ControlType=[System.Windows.Automation.ControlType]::Edit}
            $field.SetFocus()
            if ($Name -eq 'page-tabs-root') {
                [Windows.Forms.SendKeys]::SendWait('^w')
                Assert-PageTabs tour-closed
                [Windows.Forms.SendKeys]::SendWait('^w')
                Trace page-close --message refused --level INFO --event-field 'reason=the root cannot be closed'
                Assert-PageTabs tour-closed
            } else {
                [Windows.Forms.SendKeys]::SendWait('^,')
                Assert-PageTabs settings
                [Windows.Forms.SendKeys]::SendWait('{ESC}')
                Assert-PageTabs escaped
                [Windows.Forms.SendKeys]::SendWait('^+{TAB}')
                Assert-PageTabs root-open
                [Windows.Forms.SendKeys]::SendWait('^{TAB}')
                Assert-PageTabs settings
                [Windows.Forms.SendKeys]::SendWait('^+{TAB}')
                Assert-PageTabs root-open
                [Windows.Forms.SendKeys]::SendWait('^{TAB}')
                Assert-PageTabs settings
                [Windows.Forms.SendKeys]::SendWait('^w')
                Assert-PageTabs returned
            }
            if ($Name -eq 'page-tabs-a11y') {
                Set-PageTabsLocale vi
                Assert-PageTabs root vi
                [Windows.Forms.SendKeys]::SendWait('^,')
                Assert-PageTabs settings vi
                [Windows.Forms.SendKeys]::SendWait('^w')
                Assert-PageTabs returned vi
                Set-PageTabsLocale en
                Assert-PageTabs returned
            }
            if ($Name -eq 'page-tabs-trace') {
                [Windows.Forms.SendKeys]::SendWait('^w')
                Assert-PageTabs tour-closed
                [Windows.Forms.SendKeys]::SendWait('^w')
                Trace page-close --message refused --level INFO --event-field 'reason=the root cannot be closed'
                Assert-PageTabs tour-closed
            }
            Capture final $script:yardWindow
            [Windows.Forms.SendKeys]::SendWait('^+w')
            if (-not $script:app.WaitForExit(10000)) { throw 'YARD window did not close' }
            $script:app.WaitForExit()
            $script:app = $null
            if ($Name -eq 'page-tabs-trace') { Invoke-PageTabsCheck trace $caseDir }
        } finally {
            Set-PageTabsLocale en
        }
    })
}

