. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
$groupsChecks = Join-Path $PSScriptRoot checks.py
function Invoke-GroupsCheck {
    $ErrorActionPreference = 'Continue'
    $output = & python -X utf8 $groupsChecks @args 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code -ne 0) {
        $detail = (($output | ForEach-Object { "$_" }) | Select-Object -Last 6) -join ' '
        throw "Settings groups evidence failed: $detail"
    }
}
function Read-GroupsNode($Element, $Parent, $Rows) {
    $id = $Rows.Count
    $c = $Element.Current
    $selected = Get-Pattern $Element ([System.Windows.Automation.SelectionItemPattern]::Pattern)
    $expanded = Get-Pattern $Element ([System.Windows.Automation.ExpandCollapsePattern]::Pattern)
    $value = Get-Pattern $Element ([System.Windows.Automation.ValuePattern]::Pattern)
    $textPattern = Get-Pattern $Element ([System.Windows.Automation.TextPattern]::Pattern)
    $Rows.Add([pscustomobject]@{ id=$id; parent=$Parent; name=$c.Name
        role=$c.ControlType.ProgrammaticName; focused=$c.HasKeyboardFocus
        selected=$(if ($selected) { $selected.Current.IsSelected } else { $false })
        expanded=$(if ($expanded) { $expanded.Current.ExpandCollapseState -eq [System.Windows.Automation.ExpandCollapseState]::Expanded } else { $null })
        value=$(if ($value) { $value.Current.Value } elseif ($textPattern) { $textPattern.DocumentRange.GetText(-1).Trim() } else { '' }) })
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Element)
    while ($child) {
        Read-GroupsNode $child $id $Rows
        $child = $walker.GetNextSibling($child)
    }
}
function Assert-Groups([string]$Phase, [string]$Page='general', [string]$Locale='en') {
    $state = @{ error = '' }
    try {
        [void](Wait-Observation "Settings groups $Phase $Page $Locale" {
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            $rows = [System.Collections.Generic.List[object]]::new()
            Read-GroupsNode $script:yardWindow $null $rows
            $path = Join-Path $caseDir "$Locale-$Phase-$Page-uia.json"
            ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 8 | Set-Content -Encoding UTF8 $path
            $ErrorActionPreference = 'Continue'
            $output = & python -X utf8 $groupsChecks tree $path $Phase $Locale $Page 2>&1
            if ($LASTEXITCODE -eq 0) { return $true }
            $state.error = (($output | ForEach-Object { "$_" }) | Select-Object -Last 3) -join ' '
            $false
        })
    } catch {
        if ($state.error) { throw "$($_.Exception.Message): $($state.error)" }
        throw
    }
}
function Get-GroupsNode([string]$Name, $Type) {
    Wait-Observation "Settings node $Name" {
        $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        $nodes = @(Get-RawUiaDescendants $root | Where-Object { $_.Current.Name -ceq $Name -and $_.Current.ControlType -eq $Type })
        if ($nodes.Count -eq 1) { $nodes[0] }
    }
}
function Test-GroupsNodeInWindow($Node) {
    (Get-PointerTargetVisibility $Node $script:yardHandle).Valid
}
function Click-GroupsNode([string]$Name, $Type) {
    $node = Get-GroupsNode $Name $Type
    $node = Ensure-SettingsControlInView $node $Name $Type
    [void](Assert-PointerTargetVisible $node $script:yardHandle $Name)
    Click-Element $node
}
function Capture-GroupsNetwork([string]$Name) {
    $node = Get-GroupsNode Network ([System.Windows.Automation.ControlType]::ListItem)
    $b = $node.Current.BoundingRectangle
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $region = [Drawing.Rectangle]::new([int]($b.Left+40*$scale), [int]($b.Top+4*$scale), [int]($b.Width-48*$scale), [int]($b.Height-8*$scale))
    Capture $Name $null $region
}
function Set-GroupsLocale([string]$Locale) {
    & python (Join-Path $PSScriptRoot '../i18n/checks.py') seed (Join-Path $caseDir home) $Locale
    if ($LASTEXITCODE -ne 0) { throw 'Locale fixture failed' }
}
function Invoke-GroupsKeyboard([string]$Locale, [string]$InitialPage='general') {
    $titles = if ($Locale -eq 'en') { @('General','Appearance','Accessibility','Shortcuts','Network','Extensions') } else { @('Chung','Giao diện','Trợ năng','Phím tắt','Mạng','Tiện ích mở rộng') }
    $keys = @('general','appearance','accessibility','shortcuts','network','extensions')
    Assert-Groups page $InitialPage $Locale
    Click-GroupsNode $titles[0] ([System.Windows.Automation.ControlType]::ListItem)
    Assert-Groups keyboard general $Locale
    foreach ($i in 1..5) {
        [Windows.Forms.SendKeys]::SendWait('{DOWN}')
        Assert-Groups keyboard $keys[$i] $Locale
    }
    foreach ($i in 4..0) {
        [Windows.Forms.SendKeys]::SendWait('{UP}')
        Assert-Groups keyboard $keys[$i] $Locale
    }
    [Windows.Forms.SendKeys]::SendWait('{DOWN}{ENTER}')
    Assert-Groups keyboard appearance $Locale
    [Windows.Forms.SendKeys]::SendWait('{TAB}')
    Assert-Groups tab appearance $Locale
    Capture "$Locale-keyboard" $script:yardWindow
    [Windows.Forms.SendKeys]::SendWait('^w')
}
function Invoke-GroupsShortcuts([string]$Locale) {
    $page, $search, $change, $restore = if ($Locale -eq 'vi') {
        'Phím tắt', 'Tìm cài đặt', 'Thay đổi phím tắt cho', 'Khôi phục phím tắt cho'
    } else {
        'Shortcuts', 'Search settings', 'Change shortcut for', 'Restore shortcut for'
    }
    Assert-Groups page general $Locale
    Click-GroupsNode $page ([System.Windows.Automation.ControlType]::ListItem)
    Assert-Groups page shortcuts $Locale
    Click-GroupsNode $search ([System.Windows.Automation.ControlType]::Edit)
    [Windows.Forms.SendKeys]::SendWait('focus')
    Assert-Groups shortcut-list shortcuts $Locale
    Capture "$Locale-shortcuts" $script:yardWindow
    [Windows.Forms.SendKeys]::SendWait('down')
    Assert-Groups shortcut-ready shortcuts $Locale
    Click-GroupsNode "$change yard: focus down" ([System.Windows.Automation.ControlType]::Button)
    Assert-Groups shortcut-capture shortcuts $Locale
    [Windows.Forms.SendKeys]::SendWait('^j^g{ENTER}')
    Assert-Groups shortcut-saved shortcuts $Locale
    Invoke-GroupsCheck keymap $caseDir saved
    Capture "$Locale-shortcut-saved" $script:yardWindow
    Click-GroupsNode "$restore yard: focus down" ([System.Windows.Automation.ControlType]::Button)
    Assert-Groups shortcut-restored shortcuts $Locale
    Invoke-GroupsCheck keymap $caseDir restored
    [Windows.Forms.SendKeys]::SendWait('^w')
}
function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Set-GroupsLocale en
        & python (Join-Path $PSScriptRoot '../theme-color-registry/checks.py') write-settings (Join-Path $caseDir home) 'base64:eyJsYW5ndWFnZSI6eyJsb2NhbGUiOiJlbiJ9LCJ0aGVtZSI6eyJtb2RlIjoiZGFyayJ9fQ=='
        if ($LASTEXITCODE -ne 0) { throw 'Dark palette fixture failed' }
        try {
            $locale = if ($Name -eq 'settings-groups-shortcuts-vi') { 'vi' } else { 'en' }
            if ($locale -eq 'vi') { Set-GroupsLocale vi }
            Start-Yard $feature.tour 1
            Trace a11y-tour-init
            Focus-Window $script:yardHandle
            [Windows.Forms.SendKeys]::SendWait('^,')
            if ($Name -like 'settings-groups-shortcuts*') {
                Invoke-GroupsShortcuts $locale
            } elseif ($Name -eq 'settings-groups-keyboard-a11y') {
                Invoke-GroupsKeyboard en
                Set-GroupsLocale vi
                [Windows.Forms.SendKeys]::SendWait('^,')
                Invoke-GroupsKeyboard vi appearance
            } else {
                Assert-Groups page
                Capture general $script:yardWindow
                Click-GroupsNode Appearance ([System.Windows.Automation.ControlType]::ListItem)
                Assert-Groups page appearance
                Capture appearance $script:yardWindow
                if ($Name -eq 'settings-groups-advanced') {
                    Assert-Groups collapsed appearance
                    $reached = $false
                    foreach ($i in 1..40) {
                        $node = Get-GroupsNode Advanced ([System.Windows.Automation.ControlType]::Button)
                        if ($node.Current.HasKeyboardFocus) { $reached = $true; break }
                        [Windows.Forms.SendKeys]::SendWait('{TAB}')
                        Start-Sleep -Milliseconds 80
                    }
                    if (-not $reached) { throw 'Advanced is not keyboard reachable' }
                    $scrollTimer = [Diagnostics.Stopwatch]::StartNew()
                    $inView = $false
                    do {
                        try {
                            $node = Get-GroupsNode Advanced ([System.Windows.Automation.ControlType]::Button)
                            if (Test-GroupsNodeInWindow $node) { $inView = $true; break }
                        } catch [System.Windows.Automation.ElementNotAvailableException] {}
                        Start-Sleep -Milliseconds 100
                    } while ($scrollTimer.Elapsed.TotalMilliseconds -lt 1000)
                    if (-not $inView) {
                        $node = Get-GroupsNode Advanced ([System.Windows.Automation.ControlType]::Button)
                        $vis = Get-PointerTargetVisibility $node $script:yardHandle
                        if ($node.Current.HasKeyboardFocus) {
                            if ($vis.InWindow -and -not $vis.InWorkArea) {
                                throw "Focused Advanced button not scrolled into view (settings-groups.md:70): target at ($($vis.X), $($vis.Y)) is outside screen work area (under the taskbar)"
                            }
                            throw 'Focused Advanced button not scrolled into view (settings-groups.md:70)'
                        }
                        [void](Assert-PointerTargetVisible $node $script:yardHandle 'Advanced')
                    }
                    [Windows.Forms.SendKeys]::SendWait('{ENTER}')
                    Assert-Groups expanded appearance
                    Capture expanded $script:yardWindow
                    $node = Get-GroupsNode Advanced ([System.Windows.Automation.ControlType]::Button)
                    $vis = Get-PointerTargetVisibility $node $script:yardHandle
                    if ($node.Current.HasKeyboardFocus -and -not $vis.Valid) {
                        if ($vis.InWindow -and -not $vis.InWorkArea) {
                            throw "Focused Advanced button not scrolled into view (settings-groups.md:70): target at ($($vis.X), $($vis.Y)) is outside screen work area (under the taskbar)"
                        }
                        throw 'Focused Advanced button not scrolled into view (settings-groups.md:70)'
                    }
                    Click-GroupsNode Advanced ([System.Windows.Automation.ControlType]::Button)
                    Assert-Groups collapsed appearance
                    Capture collapsed $script:yardWindow
                }
                if ($Name -in @('settings-groups-search','settings-groups-trace')) {
                    Capture-GroupsNetwork network-before
                    Click-GroupsNode 'Search settings' ([System.Windows.Automation.ControlType]::Edit)
                    [Windows.Forms.SendKeys]::SendWait('system')
                    Assert-Groups search appearance
                    Capture search $script:yardWindow
                    Capture-GroupsNetwork network-dimmed
                    Invoke-GroupsCheck dim (Join-Path $caseDir network-before.png) (Join-Path $caseDir network-dimmed.png)
                    [Windows.Forms.SendKeys]::SendWait('^as44-nomatch-7291')
                    Assert-Groups empty appearance
                    Capture empty $script:yardWindow
                    [Windows.Forms.SendKeys]::SendWait('^a{BACKSPACE}')
                    Assert-Groups page appearance
                    Capture cleared $script:yardWindow
                    if ($Name -eq 'settings-groups-trace') {
                        Click-GroupsNode 'Ui font size' ([System.Windows.Automation.ControlType]::Edit)
                        [Windows.Forms.SendKeys]::SendWait('^aS44-private-value-7291')
                        [void](Wait-Observation 'private font draft entered' {
                            $node = Get-GroupsNode 'Ui font size' ([System.Windows.Automation.ControlType]::Edit)
                            $pattern = Get-Pattern $node ([System.Windows.Automation.ValuePattern]::Pattern)
                            $pattern -and $pattern.Current.Value -ceq 'S44-private-value-7291'
                        })
                        [Windows.Forms.SendKeys]::SendWait('{ENTER}')
                        [void](Wait-Observation 'private refused font draft error' {
                            $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                            $node = Get-GroupsNode 'Ui font size' ([System.Windows.Automation.ControlType]::Edit)
                            $pattern = Get-Pattern $node ([System.Windows.Automation.ValuePattern]::Pattern)
                            $reverted = $pattern -and $pattern.Current.Value -ceq ''
                            $err = @(Get-RawUiaDescendants $root | Where-Object { $_.Current.Name -ceq 'Enter a number.' })
                            $reverted -and $err.Count -ge 1
                        })
                        Assert-Groups page appearance
                        Click-GroupsNode Network ([System.Windows.Automation.ControlType]::ListItem)
                        Assert-Groups page network
                    }
                }
                [Windows.Forms.SendKeys]::SendWait('^w')
            }
            Set-GroupsLocale en
            [Windows.Forms.SendKeys]::SendWait('^+w')
            if (-not $script:app.WaitForExit(10000)) { throw 'YARD window did not close' }
            $script:app.WaitForExit()
            $script:app = $null
            if ($Name -eq 'settings-groups-trace') { Invoke-GroupsCheck trace $caseDir }
        } finally {
            Set-GroupsLocale en
        }
    })
}
